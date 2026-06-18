"""火山引擎 ASR 适配器 — classic streaming ASR implementation."""

from __future__ import annotations

import gzip
import json
import struct
import uuid

import websockets

from core.logger import get_logger
from providers.base import BaseASRProvider

logger = get_logger("volcengine_asr")

_PROTOCOL_VERSION = 0x1
_HEADER_SIZE = 0x1
_FULL_CLIENT_REQUEST = 0x1
_AUDIO_ONLY_REQUEST = 0x2
_FULL_SERVER_RESPONSE = 0x9
_SERVER_ERROR_RESPONSE = 0xF
_NO_SEQUENCE = 0x0
_LAST_PACKET_NO_SEQUENCE = 0x2
_JSON_SERIALIZATION = 0x1
_NO_SERIALIZATION = 0x0
_GZIP_COMPRESSION = 0x1


def _normalize_language(language: str) -> str:
    mapping = {
        "zh": "zh-CN",
        "en": "en-US",
        "yue": "yue-CN",
        "ja": "ja-JP",
    }
    return mapping.get(language, language or "zh-CN")


def _normalize_audio_meta(audio_format: str, codec: str | None) -> tuple[str, str]:
    fmt = (audio_format or "wav").lower()
    normalized_codec = (codec or "raw").lower()

    if fmt == "opus":
        # Classic streaming ASR expects Opus audio inside an Ogg container.
        fmt = "ogg"
        normalized_codec = "opus"
    elif fmt == "ogg":
        normalized_codec = "opus"
    elif fmt in {"wav", "pcm"}:
        normalized_codec = "raw"

    return fmt, normalized_codec


def _build_header(
    message_type: int,
    message_flags: int,
    serialization: int,
    compression: int,
) -> bytes:
    return bytes(
        [
            (_PROTOCOL_VERSION << 4) | _HEADER_SIZE,
            (message_type << 4) | message_flags,
            (serialization << 4) | compression,
            0x00,
        ]
    )


def _build_full_request(payload: dict) -> bytes:
    body = gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    header = _build_header(
        _FULL_CLIENT_REQUEST,
        _NO_SEQUENCE,
        _JSON_SERIALIZATION,
        _GZIP_COMPRESSION,
    )
    return header + struct.pack(">I", len(body)) + body


def _build_last_audio_request(audio: bytes) -> bytes:
    body = gzip.compress(audio)
    header = _build_header(
        _AUDIO_ONLY_REQUEST,
        _LAST_PACKET_NO_SEQUENCE,
        _NO_SERIALIZATION,
        _GZIP_COMPRESSION,
    )
    return header + struct.pack(">I", len(body)) + body


def _decode_server_frame(frame: bytes) -> tuple[int, int, dict | str]:
    if len(frame) < 4:
        raise RuntimeError("Invalid Volcengine ASR frame: header too short")

    header_size = (frame[0] & 0x0F) * 4
    message_type = (frame[1] >> 4) & 0x0F
    message_flags = frame[1] & 0x0F
    serialization = (frame[2] >> 4) & 0x0F
    compression = frame[2] & 0x0F

    if message_type == _SERVER_ERROR_RESPONSE:
        if len(frame) < header_size + 8:
            raise RuntimeError("Invalid Volcengine ASR error frame")
        error_code = struct.unpack(">I", frame[header_size: header_size + 4])[0]
        payload_size = struct.unpack(">I", frame[header_size + 4: header_size + 8])[0]
        payload = frame[header_size + 8: header_size + 8 + payload_size]
        if compression == _GZIP_COMPRESSION:
            payload = gzip.decompress(payload)
        message = payload.decode("utf-8", errors="replace")
        raise RuntimeError(f"Volcengine ASR error {error_code}: {message}")

    if message_type != _FULL_SERVER_RESPONSE:
        return message_type, message_flags, {}

    if len(frame) < header_size + 4:
        raise RuntimeError("Invalid Volcengine ASR response frame")

    # Classic streaming ASR v2 response layout is:
    #   header + payload_size(4B) + payload
    # It does not include the extra 4-byte sequence field used by some other ASR APIs.
    payload_size = struct.unpack(">I", frame[header_size: header_size + 4])[0]
    payload = frame[header_size + 4: header_size + 4 + payload_size]
    if compression == _GZIP_COMPRESSION:
        payload = gzip.decompress(payload)
    if serialization == _JSON_SERIALIZATION:
        return message_type, message_flags, json.loads(payload.decode("utf-8"))
    return message_type, message_flags, payload.decode("utf-8", errors="replace")


class VolcengineASRProvider(BaseASRProvider):
    name = "volcengine"

    def __init__(
        self,
        app_id: str,
        access_token: str,
        cluster: str = "volcengine_input_common",
        endpoint: str = "wss://openspeech.bytedance.com/api/v2/asr",
    ):
        self.app_id = app_id
        self.access_token = access_token
        self.cluster = cluster
        self.endpoint = endpoint or "wss://openspeech.bytedance.com/api/v2/asr"

    async def recognize(self, audio: bytes, language: str = "zh", **kwargs) -> str:
        if not audio:
            return ""

        audio_format, codec = _normalize_audio_meta(
            kwargs.get("audio_format") or kwargs.get("format") or "wav",
            kwargs.get("codec"),
        )
        sample_rate = int(kwargs.get("sample_rate") or kwargs.get("rate") or 16000)
        bits = int(kwargs.get("bits") or 16)
        channel = int(kwargs.get("channels") or kwargs.get("channel") or 1)
        uid = kwargs.get("uid") or kwargs.get("device_id") or "volly-device"

        payload = {
            "app": {
                "appid": self.app_id,
                "token": self.access_token,
                "cluster": self.cluster,
            },
            "user": {"uid": uid},
            "audio": {
                "format": audio_format,
                "codec": codec,
                "rate": sample_rate,
                "bits": bits,
                "channel": channel,
            },
            "request": {
                "reqid": str(uuid.uuid4()),
                "sequence": 1,
                "nbest": 1,
                "show_utterances": True,
                "result_type": "single",
                "vad_signal": False,
                "workflow": "audio_in,resample,partition,vad,fe,decode,itn,nlu_punctuate",
            },
        }
        normalized_language = _normalize_language(language)
        if normalized_language:
            payload["audio"]["language"] = normalized_language

        connect_headers = {
            # Classic ASR uses token auth via Authorization header during WS upgrade.
            "Authorization": f"Bearer; {self.access_token}",
        }

        logger.info(
            f"Volcengine ASR request: format={audio_format}, codec={codec}, "
            f"sample_rate={sample_rate}, bytes={len(audio)}, cluster={self.cluster}"
        )

        async with websockets.connect(
            self.endpoint,
            additional_headers=connect_headers,
            ping_interval=None,
            close_timeout=5,
        ) as websocket:
            await websocket.send(_build_full_request(payload))
            await websocket.send(_build_last_audio_request(audio))

            result_text = ""
            while True:
                frame = await websocket.recv()
                if not isinstance(frame, bytes):
                    continue

                message_type, _message_flags, response = _decode_server_frame(frame)
                if message_type != _FULL_SERVER_RESPONSE or not isinstance(response, dict):
                    continue

                code = response.get("code")
                if code not in {None, 1000}:
                    raise RuntimeError(
                        f"Volcengine ASR failed: code={code}, message={response.get('message', '')}"
                    )

                result_items = response.get("result") or []
                if result_items:
                    text = (result_items[0].get("text") or "").strip()
                    if text:
                        result_text = text

                if response.get("sequence", 0) < 0:
                    return result_text
