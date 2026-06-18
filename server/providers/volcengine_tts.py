"""Volcengine V1 streaming TTS provider (ws_binary protocol)."""

from __future__ import annotations

import gzip
import json
import struct
import uuid
from typing import Any

from core.logger import get_logger
from providers.base import BaseTTSProvider
from services.audio_convert import encode_pcm_to_opus_packets

logger = get_logger("volcengine_tts")

# ---------------------------------------------------------------------------
# V1 ws_binary protocol constants
# Byte[0]: (protocol_version << 4) | header_size   → 0x11
# Byte[1]: (message_type << 4)     | flags
# Byte[2]: (serialization << 4)    | compression
# Byte[3]: reserved = 0x00
# Then: 4-byte big-endian payload_size + payload
# ---------------------------------------------------------------------------

_HEADER_BYTE0 = 0x11  # version=1, header_size=1 (4 bytes)

# Message types (upper nibble of byte[1])
_MSG_FULL_CLIENT_REQUEST = 0x1
_MSG_FULL_SERVER_RESPONSE = 0x9
_MSG_AUDIO_ONLY_RESPONSE = 0xB
_MSG_ERROR_RESPONSE = 0xF

# Serialization (upper nibble of byte[2])
_SERIAL_JSON = 0x1

# Compression (lower nibble of byte[2])
_COMPRESS_GZIP = 0x1


class VolcengineTTSProvider(BaseTTSProvider):
    """火山引擎普通流式语音合成 (V1 ws_binary)."""

    name = "volcengine"

    def __init__(
        self,
        app_id: str = "",
        access_token: str = "",
        cluster: str = "volcano_tts",
        endpoint: str = "",
        sample_rate: int = 16000,
        default_voice_id: str = "zh_female_cancan_mars_bigtts",
        opus_frame_ms: int = 20,
        opus_bitrate: int = 24000,
    ):
        self.app_id = app_id
        self.access_token = access_token
        self.cluster = cluster or "volcano_tts"
        self.endpoint = (
            endpoint
            or "wss://openspeech.bytedance.com/api/v1/tts/ws_binary"
        )
        self.sample_rate = sample_rate
        self.default_voice_id = default_voice_id
        self.opus_frame_ms = opus_frame_ms
        self.opus_bitrate = opus_bitrate

    # ---- public API --------------------------------------------------------

    async def synthesize_packets(
        self,
        text: str,
        voice_id: str = "zh_female_cancan_mars_bigtts",
        speed: float = 1.0,
        **kwargs,
    ) -> list[bytes]:
        """合成文本 → 裸 Opus packets（供 /ws 下发设备）."""
        normalized = (text or "").strip()
        if not normalized:
            return []

        pcm_bytes = await self._synthesize_pcm(
            normalized,
            voice_id=voice_id,
            speed=speed,
            uid=str(kwargs.get("uid") or kwargs.get("device_id") or "volly_cloud"),
        )
        return encode_pcm_to_opus_packets(
            pcm_bytes,
            sample_rate_hz=self.sample_rate,
            channels=1,
            frame_ms=self.opus_frame_ms,
            bitrate=self.opus_bitrate,
        )

    async def synthesize(
        self,
        text: str,
        voice_id: str = "zh_female_cancan_mars_bigtts",
        speed: float = 1.0,
        **kwargs,
    ) -> bytes:
        packets = await self.synthesize_packets(
            text, voice_id=voice_id, speed=speed, **kwargs,
        )
        return b"".join(packets)

    # ---- internal ----------------------------------------------------------

    def _normalize_voice_id(self, voice_id: str) -> str:
        v = (voice_id or "").strip()
        if v in {"", "default", "mock", "zh_female_warm"}:
            return self.default_voice_id
        return v

    @staticmethod
    def _build_request_frame(payload_dict: dict) -> bytes:
        """构建 V1 ws_binary 客户端请求帧 (JSON + gzip)."""
        json_bytes = json.dumps(payload_dict, ensure_ascii=False).encode("utf-8")
        compressed = gzip.compress(json_bytes)
        header = bytes([
            _HEADER_BYTE0,                                    # 0x11
            (_MSG_FULL_CLIENT_REQUEST << 4) | 0x00,           # 0x10
            (_SERIAL_JSON << 4) | _COMPRESS_GZIP,             # 0x11
            0x00,                                              # reserved
        ])
        return header + struct.pack(">I", len(compressed)) + compressed

    @staticmethod
    def _parse_response_frame(data: bytes) -> dict[str, Any]:
        """解析 V1 ws_binary 服务端响应帧."""
        if len(data) < 4:
            raise ValueError("volcengine tts v1: frame too short")

        msg_type = (data[1] >> 4) & 0x0F
        msg_flags = data[1] & 0x0F
        serialization = (data[2] >> 4) & 0x0F
        compression = data[2] & 0x0F
        offset = 4

        # --- error frame ---
        if msg_type == _MSG_ERROR_RESPONSE:
            code = struct.unpack(">I", data[offset:offset + 4])[0]
            offset += 4
            payload_size = struct.unpack(">I", data[offset:offset + 4])[0]
            offset += 4
            payload = data[offset:offset + payload_size]
            if compression == _COMPRESS_GZIP and payload:
                payload = gzip.decompress(payload)
            return {
                "type": "error",
                "code": code,
                "message": payload.decode("utf-8", errors="replace"),
            }

        # --- audio-only response ---
        # V1 ws_binary audio-only frame layout depends on flags (lower nibble of byte[1]):
        #   flags == 0: header(4) + payload_size(4) + audio_data  (no sequence)
        #   flags != 0: header(4) + sequence(4) + payload_size(4) + audio_data
        #               sequence < 0 (typically -1) means last chunk
        if msg_type == _MSG_AUDIO_ONLY_RESPONSE:
            if msg_flags == 0:
                # No sequence number — raw audio follows header directly
                payload_size = struct.unpack(">I", data[offset:offset + 4])[0]
                offset += 4
                payload = data[offset:offset + payload_size]
                return {"type": "audio", "data": payload, "is_last": False}
            else:
                # With sequence number
                sequence = struct.unpack(">i", data[offset:offset + 4])[0]
                offset += 4
                payload_size = struct.unpack(">I", data[offset:offset + 4])[0]
                offset += 4
                payload = data[offset:offset + payload_size]
                is_last = sequence < 0
                return {
                    "type": "audio",
                    "data": payload,
                    "is_last": is_last,
                    "sequence": sequence,
                }

        # --- full server response / other: header(4) + payload_size(4) + payload ---
        payload_size = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4
        payload = data[offset:offset + payload_size]

        if msg_type == _MSG_FULL_SERVER_RESPONSE:
            if compression == _COMPRESS_GZIP and payload:
                payload = gzip.decompress(payload)
            json_payload = None
            if serialization == _SERIAL_JSON and payload:
                json_payload = json.loads(payload.decode("utf-8"))
            return {"type": "server_response", "json": json_payload}

        return {"type": "unknown", "msg_type": msg_type}

    async def _synthesize_pcm(
        self,
        text: str,
        voice_id: str,
        speed: float,
        uid: str,
    ) -> bytes:
        try:
            import websockets
        except ImportError as exc:
            raise RuntimeError("Missing `websockets` package") from exc

        req_id = str(uuid.uuid4())
        speaker = self._normalize_voice_id(voice_id)

        payload = {
            "app": {
                "appid": self.app_id,
                "token": self.access_token,
                "cluster": self.cluster,
            },
            "user": {"uid": uid},
            "audio": {
                "voice_type": speaker,
                "encoding": "pcm",
                "rate": self.sample_rate,
                "speed_ratio": speed,
            },
            "request": {
                "reqid": req_id,
                "text": text,
                "text_type": "plain",
                "operation": "submit",
            },
        }

        logger.info(
            f"Volcengine TTS V1 start reqid={req_id} "
            f"cluster={self.cluster} voice={speaker} text_len={len(text)}"
        )

        frame = self._build_request_frame(payload)
        headers = {"Authorization": f"Bearer;{self.access_token}"}

        pcm_chunks: list[bytes] = []

        async with websockets.connect(
            self.endpoint,
            additional_headers=headers,
            max_size=None,
            open_timeout=10,
            close_timeout=5,
        ) as ws:
            await ws.send(frame)

            try:
                while True:
                    resp = await ws.recv()
                    if isinstance(resp, str):
                        raise RuntimeError(f"Volcengine TTS V1 unexpected text: {resp}")

                    parsed = self._parse_response_frame(resp)

                    if parsed["type"] == "error":
                        raise RuntimeError(
                            f"Volcengine TTS V1 error code={parsed['code']}: "
                            f"{parsed['message']}"
                        )

                    if parsed["type"] == "audio":
                        if parsed["data"]:
                            pcm_chunks.append(parsed["data"])
                            logger.debug(
                                f"Volcengine TTS V1 audio chunk "
                                f"seq={parsed.get('sequence', 'n/a')} "
                                f"chunk_bytes={len(parsed['data'])} "
                                f"is_last={parsed['is_last']}"
                            )
                        if parsed["is_last"]:
                            break
                        continue

                    if parsed["type"] == "server_response":
                        logger.info(f"Volcengine TTS V1 server_response: {parsed['json']}")
                        break

                    logger.debug(f"Volcengine TTS V1 unknown frame: {parsed}")
            except websockets.exceptions.ConnectionClosed:
                # Server closed after sending all audio (common with flags==0 frames)
                logger.debug("Volcengine TTS V1 connection closed by server")

        pcm_bytes = b"".join(pcm_chunks)
        if not pcm_bytes:
            raise RuntimeError("Volcengine TTS V1 returned empty PCM")

        logger.info(
            f"Volcengine TTS V1 done reqid={req_id} "
            f"voice={speaker} pcm_bytes={len(pcm_bytes)}"
        )
        return pcm_bytes
