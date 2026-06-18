#!/usr/bin/env python3
"""WebSocket auto-mode simulator for `/ws`.

Purpose:
- Simulate a device session without physical hardware.
- Send `hello` + `listen.start(mode=auto)` to the server.
- Stream raw Opus packets frame-by-frame.
- Observe whether the server-side VAD sends `listen.stop(source=server_vad)`.

Packet sources:
1. `--wav-file`: read PCM WAV and encode it into raw Opus packets with `opuslib`
2. `--packet-file`: read length-prefixed raw Opus packets from disk

Recommended first use:
  python3 tests/test_ws_auto_mode.py \
    --wav-file ./sample.wav \
    --opus-lib /path/to/libopus.so.or.dylib \
    --insecure
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Simulate `/ws` auto mode with raw Opus packets")
    parser.add_argument(
        "--base-url",
        default="https://115.190.199.42",
        help="Service base URL, e.g. https://115.190.199.42",
    )
    parser.add_argument("--device-id", default="teddy_001", help="Device ID")
    parser.add_argument("--token", default="", help="Fallback token if /ota returns none")
    parser.add_argument(
        "--wav-file",
        default="",
        help="PCM s16le mono 16kHz WAV to encode into raw Opus packets",
    )
    parser.add_argument(
        "--packet-file",
        default="",
        help="Length-prefixed raw Opus packet file, e.g. data/raw_opus_packets.bin",
    )
    parser.add_argument(
        "--opus-lib",
        default="",
        help="Optional libopus path for local macOS/non-standard runtime loading",
    )
    parser.add_argument("--sample-rate", type=int, default=16000, help="Sample rate")
    parser.add_argument("--channels", type=int, default=1, help="Channel count")
    parser.add_argument("--frame-ms", type=int, default=20, help="Frame size for Opus packets")
    parser.add_argument("--bitrate", type=int, default=24000, help="Target Opus bitrate")
    parser.add_argument(
        "--pre-silence-ms",
        type=int,
        default=0,
        help="Prepend silence before speech, useful for VAD observation",
    )
    parser.add_argument(
        "--post-silence-ms",
        type=int,
        default=1200,
        help="Append silence after speech, useful for server-side VAD endpoint detection",
    )
    parser.add_argument(
        "--packet-delay-ms",
        type=int,
        default=20,
        help="Delay between WS binary packets; default matches frame-ms",
    )
    parser.add_argument(
        "--wait-after-stream-ms",
        type=int,
        default=15000,
        help="How long to wait for server messages after all packets are sent",
    )
    parser.add_argument(
        "--fallback-send-stop",
        action="store_true",
        help="If server does not stop in time, send client listen.stop before exit",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS verification for HTTPS/WSS",
    )
    return parser.parse_args()


def fetch_ota(base_url: str, device_id: str, insecure: bool) -> dict:
    payload = json.dumps(
        {
            "device_id": device_id,
            "chip_model": "SIMULATOR",
            "firmware_version": "auto-mode-lab",
            "language": "zh-CN",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/ota",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Device-Id": device_id,
        },
    )
    context = ssl._create_unverified_context() if insecure else None
    with urllib.request.urlopen(request, context=context, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _configure_local_opus_env(opus_lib: str) -> None:
    if not opus_lib:
        return

    os.environ["OPUS_LIBRARY"] = opus_lib
    lib_dir = str(Path(opus_lib).parent)
    dyld_key = "DYLD_LIBRARY_PATH"
    current = os.environ.get(dyld_key, "")
    if lib_dir not in current.split(":"):
        os.environ[dyld_key] = lib_dir + (":" + current if current else "")


def _read_wav_pcm(path: Path, sample_rate: int, channels: int) -> bytes:
    with wave.open(str(path), "rb") as wav:
        if wav.getframerate() != sample_rate:
            raise ValueError(
                f"WAV sample rate mismatch: expected {sample_rate}, got {wav.getframerate()}"
            )
        if wav.getnchannels() != channels:
            raise ValueError(
                f"WAV channels mismatch: expected {channels}, got {wav.getnchannels()}"
            )
        if wav.getsampwidth() != 2:
            raise ValueError("Only PCM s16le WAV is supported")
        return wav.readframes(wav.getnframes())


def _silence_pcm(sample_rate: int, channels: int, duration_ms: int) -> bytes:
    if duration_ms <= 0:
        return b""
    samples = int(sample_rate * duration_ms / 1000)
    return b"\x00\x00" * samples * channels


def _encode_pcm_to_opus_packets(
    pcm: bytes,
    sample_rate: int,
    channels: int,
    frame_ms: int,
    bitrate: int,
) -> list[bytes]:
    import opuslib  # type: ignore
    from opuslib import Encoder  # type: ignore

    encoder = Encoder(sample_rate, channels, "audio")
    try:
        encoder.bitrate = bitrate
    except opuslib.OpusError as exc:
        print(
            f"WARN: failed to set encoder bitrate={bitrate}, using opus default ({exc})",
            flush=True,
        )

    samples_per_frame = int(sample_rate * frame_ms / 1000)
    frame_bytes = samples_per_frame * channels * 2
    packets: list[bytes] = []

    for offset in range(0, len(pcm), frame_bytes):
        chunk = pcm[offset : offset + frame_bytes]
        if len(chunk) < frame_bytes:
            chunk = chunk + b"\x00" * (frame_bytes - len(chunk))
        packets.append(encoder.encode(chunk, samples_per_frame))
    return packets


def _load_length_prefixed_packets(path: Path) -> list[bytes]:
    data = path.read_bytes()
    packets: list[bytes] = []
    cursor = 0
    while cursor + 4 <= len(data):
        size = struct.unpack(">I", data[cursor : cursor + 4])[0]
        cursor += 4
        packet = data[cursor : cursor + size]
        if len(packet) != size:
            raise ValueError("Corrupted packet file: incomplete packet data")
        packets.append(packet)
        cursor += size
    return packets


def build_packets(args: argparse.Namespace) -> list[bytes]:
    if bool(args.wav_file) == bool(args.packet_file):
        raise ValueError("Use exactly one of --wav-file or --packet-file")

    if args.packet_file:
        packet_path = Path(args.packet_file)
        if not packet_path.exists():
            raise FileNotFoundError(f"Packet file not found: {packet_path}")
        return _load_length_prefixed_packets(packet_path)

    wav_path = Path(args.wav_file)
    if not wav_path.exists():
        raise FileNotFoundError(f"WAV file not found: {wav_path}")

    _configure_local_opus_env(args.opus_lib)
    pcm = _read_wav_pcm(wav_path, args.sample_rate, args.channels)
    pcm = (
        _silence_pcm(args.sample_rate, args.channels, args.pre_silence_ms)
        + pcm
        + _silence_pcm(args.sample_rate, args.channels, args.post_silence_ms)
    )
    return _encode_pcm_to_opus_packets(
        pcm,
        sample_rate=args.sample_rate,
        channels=args.channels,
        frame_ms=args.frame_ms,
        bitrate=args.bitrate,
    )


@dataclass
class SessionState:
    server_stop_received: bool = False
    tts_stop_received: bool = False
    stt_text: str = ""
    tts_text: str = ""


async def receive_messages(websocket, state: SessionState) -> None:
    while True:
        message = await websocket.recv()
        if isinstance(message, bytes):
            print(f"<== binary audio: {len(message)} bytes")
            continue

        print(f"<== json: {message}")
        try:
            payload = json.loads(message)
        except json.JSONDecodeError:
            continue

        if payload.get("type") == "listen" and payload.get("state") == "stop":
            state.server_stop_received = True
        elif payload.get("type") == "stt":
            state.stt_text = payload.get("text", "")
        elif payload.get("type") == "tts" and payload.get("state") == "sentence_start":
            state.tts_text = payload.get("text", "")
        elif payload.get("type") == "tts" and payload.get("state") == "stop":
            state.tts_stop_received = True
            break


async def run_session(args: argparse.Namespace, packets: list[bytes]) -> int:
    try:
        import websockets
    except ImportError as exc:
        print("ERROR: missing websockets package", file=sys.stderr)
        raise exc

    try:
        ota = fetch_ota(args.base_url, args.device_id, args.insecure)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"ERROR: ota failed: HTTP {exc.code} {body}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"ERROR: ota failed: {exc}", file=sys.stderr)
        return 1
    print("==> OTA response")
    print(json.dumps(ota, ensure_ascii=False, indent=2))

    ws_info = ota.get("websocket") or {}
    ws_url = ws_info.get("url")
    if not ws_url:
        print("ERROR: ota response missing websocket.url", file=sys.stderr)
        return 1

    token = ws_info.get("token") or args.token
    headers = {
        "Device-Id": args.device_id,
        "Protocol-Version": "1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    ssl_context = None
    if args.insecure and ws_url.startswith("wss://"):
        ssl_context = ssl._create_unverified_context()

    print(f"==> connecting: {ws_url}")
    state = SessionState()
    async with websockets.connect(
        ws_url,
        additional_headers=headers,
        ssl=ssl_context,
        open_timeout=10,
        close_timeout=5,
    ) as websocket:
        receiver = asyncio.create_task(receive_messages(websocket, state))
        try:
            hello = {
                "type": "hello",
                "version": 1,
                "transport": "websocket",
                "features": {"mcp": False},
                "audio_params": {
                    "format": "opus",
                    "sample_rate": args.sample_rate,
                    "channels": args.channels,
                    "frame_duration": args.frame_ms,
                },
            }
            print("==> send hello")
            await websocket.send(json.dumps(hello))
            await asyncio.sleep(0.1)

            start = {
                "type": "listen",
                "state": "start",
                "mode": "auto",
            }
            print("==> send listen.start mode=auto")
            await websocket.send(json.dumps(start))

            start_ts = time.time()
            for index, packet in enumerate(packets, start=1):
                await websocket.send(packet)
                if index == 1 or index % 20 == 0 or index == len(packets):
                    elapsed = int((time.time() - start_ts) * 1000)
                    print(
                        f"==> sent packet #{index}/{len(packets)} "
                        f"size={len(packet)} elapsed_ms={elapsed}"
                    )
                await asyncio.sleep(args.packet_delay_ms / 1000)

            print(
                f"==> finished streaming packets, waiting up to {args.wait_after_stream_ms}ms "
                f"for server VAD / downstream messages"
            )

            try:
                await asyncio.wait_for(receiver, timeout=args.wait_after_stream_ms / 1000)
            except asyncio.TimeoutError:
                print("!! timeout waiting for server response")
                if args.fallback_send_stop:
                    print("==> fallback send client listen.stop")
                    await websocket.send(json.dumps({"type": "listen", "state": "stop"}))
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(receiver, timeout=10)
                else:
                    receiver.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await receiver
        finally:
            if not receiver.done():
                receiver.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await receiver

    print("==> session summary")
    print(
        json.dumps(
            {
                "server_stop_received": state.server_stop_received,
                "stt_text": state.stt_text,
                "tts_text": state.tts_text,
                "tts_stop_received": state.tts_stop_received,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    args = parse_args()
    try:
        packets = build_packets(args)
    except Exception as exc:
        print(f"ERROR: failed to build packets: {exc}", file=sys.stderr)
        return 1

    print(
        f"==> packet source ready: packets={len(packets)} "
        f"frame_ms={args.frame_ms} pre_silence_ms={args.pre_silence_ms} "
        f"post_silence_ms={args.post_silence_ms}"
    )
    return asyncio.run(run_session(args, packets))


if __name__ == "__main__":
    raise SystemExit(main())
