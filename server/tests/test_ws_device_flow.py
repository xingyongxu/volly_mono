#!/usr/bin/env python3
"""Simulate a Xiaozhi-like device talking to `/ota` and `/ws`."""

from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Simulate device -> server flow for /ota and /ws"
    )
    parser.add_argument(
        "--base-url",
        default="https://115.190.199.42",
        help="Base service URL, e.g. https://115.190.199.42",
    )
    parser.add_argument(
        "--device-id",
        default="teddy_001",
        help="Device ID used in OTA and WS",
    )
    parser.add_argument(
        "--token",
        default="",
        help="Fallback token when /ota does not return one",
    )
    parser.add_argument(
        "--audio-file",
        default="",
        help="Optional binary audio file to send to /ws",
    )
    parser.add_argument(
        "--detect-text",
        default="你好，这是一次设备到服务器的联调测试",
        help="Optional text sent via listen.detect to simulate local wake/ASR result",
    )
    parser.add_argument(
        "--skip-detect",
        action="store_true",
        help="Do not send listen.detect; rely on uploaded audio only",
    )
    parser.add_argument(
        "--frame-bytes",
        type=int,
        default=3200,
        help="Chunk size for each binary frame when --audio-file is set",
    )
    parser.add_argument(
        "--frame-delay-ms",
        type=int,
        default=80,
        help="Delay between binary frames",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification for HTTPS/WSS",
    )
    parser.add_argument(
        "--enable-mcp",
        action="store_true",
        help="Advertise hello.features.mcp and verify tools/list cache flow",
    )
    return parser.parse_args()


def fetch_ota(base_url: str, device_id: str, insecure: bool) -> dict:
    payload = json.dumps(
        {
            "device_id": device_id,
            "chip_model": "ESP32-S3",
            "firmware_version": "1.0.0",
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


def load_audio_chunks(audio_file: str, frame_bytes: int) -> list[bytes]:
    if not audio_file:
        return []

    path = Path(audio_file)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_file}")
    data = path.read_bytes()
    return [data[i: i + frame_bytes] for i in range(0, len(data), frame_bytes)]


def build_demo_tools() -> list[dict]:
    return [
        {
            "name": "speaker.set_volume",
            "description": "Set speaker output volume",
            "input_schema": {
                "type": "object",
                "properties": {
                    "value": {"type": "integer", "minimum": 0, "maximum": 100}
                },
                "required": ["value"],
            },
        },
        {
            "name": "screen.set_brightness",
            "description": "Set display brightness",
            "input_schema": {
                "type": "object",
                "properties": {
                    "value": {"type": "integer", "minimum": 0, "maximum": 100}
                },
                "required": ["value"],
            },
        },
    ]


def extract_mcp_payload(envelope: dict) -> dict:
    payload = envelope.get("payload")
    if isinstance(payload, dict):
        return payload

    data = envelope.get("data")
    if isinstance(data, dict):
        return data
    if isinstance(data, str):
        parsed = json.loads(data)
        if isinstance(parsed, dict):
            return parsed

    rpc_keys = {"jsonrpc", "id", "method", "params", "result", "error"}
    inline_payload = {key: envelope[key] for key in rpc_keys if key in envelope}
    if inline_payload:
        return inline_payload

    raise ValueError(f"Unsupported MCP message shape: {envelope}")


@dataclass
class MCPState:
    enabled: bool
    tools: list[dict] = field(default_factory=build_demo_tools)
    server_request_id: str = ""
    cache_verify_request_id: str = "client-verify-tools-list-1"
    server_tools_list_received: bool = False
    cache_verified: bool = False
    cache_mismatch: bool = False


async def handle_mcp_message(websocket, envelope: dict, state: MCPState) -> None:
    rpc = extract_mcp_payload(envelope)
    method = rpc.get("method")
    request_id = rpc.get("id")

    if method == "tools/list":
        state.server_tools_list_received = True
        state.server_request_id = str(request_id)
        print(f"==> recv MCP tools/list request id={request_id}")
        response = {
            "type": "mcp",
            "payload": {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"tools": state.tools},
            },
        }
        print(f"==> send MCP tools/list result, tools={len(state.tools)}")
        await websocket.send(json.dumps(response))

        verify_request = {
            "type": "mcp",
            "payload": {
                "jsonrpc": "2.0",
                "id": state.cache_verify_request_id,
                "method": "tools/list",
                "params": {},
            },
        }
        print("==> request cached tools/list from server")
        await websocket.send(json.dumps(verify_request))
        return

    if request_id == state.cache_verify_request_id and "result" in rpc:
        tools = (rpc.get("result") or {}).get("tools") or []
        if tools == state.tools:
            state.cache_verified = True
            print(f"==> MCP cache verified, tools={len(tools)}")
        else:
            state.cache_mismatch = True
            print(
                "!! MCP cache mismatch:\n"
                f"expected={json.dumps(state.tools, ensure_ascii=False)}\n"
                f"actual={json.dumps(tools, ensure_ascii=False)}"
            )


async def send_device_flow(
    ws_url: str,
    device_id: str,
    token: str,
    detect_text: str,
    skip_detect: bool,
    audio_chunks: list[bytes],
    frame_delay_ms: int,
    insecure: bool,
    enable_mcp: bool,
) -> None:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError(
            "Missing `websockets` package. Install it with `pip install websockets`."
        ) from exc

    headers = {
        "Device-Id": device_id,
        "Protocol-Version": "1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    ssl_context = None
    if insecure and ws_url.startswith("wss://"):
        ssl_context = ssl._create_unverified_context()

    print(f"==> Connecting: {ws_url}")
    mcp_state = MCPState(enabled=enable_mcp)
    async with websockets.connect(
        ws_url,
        additional_headers=headers,
        ssl=ssl_context,
        open_timeout=10,
        close_timeout=5,
    ) as websocket:
        hello = {
            "type": "hello",
            "version": 1,
            "transport": "websocket",
            "features": {"mcp": enable_mcp},
            "audio_params": {
                "format": "opus",
                "sample_rate": 16000,
                "channels": 1,
                "frame_duration": 60,
            },
        }
        print("==> send hello")
        await websocket.send(json.dumps(hello))

        hello_received = False
        while not hello_received:
            raw = await websocket.recv()
            if isinstance(raw, bytes):
                print(f"<== binary audio: {len(raw)} bytes")
                continue
            print("<==", raw)
            payload = json.loads(raw)
            if payload.get("type") == "hello":
                hello_received = True
                continue
            if enable_mcp and payload.get("type") == "mcp":
                await handle_mcp_message(websocket, payload, mcp_state)

        print("==> send listen.start")
        await websocket.send(json.dumps({"type": "listen", "state": "start"}))

        if not skip_detect and detect_text:
            print(f"==> send listen.detect: {detect_text}")
            await websocket.send(
                json.dumps(
                    {
                        "type": "listen",
                        "state": "detect",
                        "text": detect_text,
                    }
                )
            )

        for index, chunk in enumerate(audio_chunks, start=1):
            print(f"==> send binary frame #{index}: {len(chunk)} bytes")
            await websocket.send(chunk)
            await asyncio.sleep(frame_delay_ms / 1000)

        print("==> send listen.stop")
        await websocket.send(json.dumps({"type": "listen", "state": "stop"}))

        while True:
            try:
                message = await asyncio.wait_for(websocket.recv(), timeout=10)
            except asyncio.TimeoutError:
                print("!! timeout waiting for server response")
                break

            if isinstance(message, bytes):
                print(f"<== binary audio: {len(message)} bytes")
                continue

            print("<== json:", message)
            try:
                payload = json.loads(message)
            except json.JSONDecodeError:
                continue

            if enable_mcp and payload.get("type") == "mcp":
                await handle_mcp_message(websocket, payload, mcp_state)
                continue

            if payload.get("type") == "tts" and payload.get("state") == "stop":
                print("==> flow completed")
                break

        if enable_mcp:
            print(
                "==> mcp summary:",
                json.dumps(
                    {
                        "server_tools_list_received": mcp_state.server_tools_list_received,
                        "cache_verified": mcp_state.cache_verified,
                        "cache_mismatch": mcp_state.cache_mismatch,
                    },
                    ensure_ascii=False,
                ),
            )


async def main() -> int:
    args = parse_args()
    try:
        ota = fetch_ota(args.base_url, args.device_id, args.insecure)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"OTA failed: HTTP {exc.code} {body}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"OTA failed: {exc}", file=sys.stderr)
        return 1

    print("==> OTA response")
    print(json.dumps(ota, ensure_ascii=False, indent=2))

    ws_info = ota.get("websocket") or {}
    ws_url = ws_info.get("url")
    if not ws_url:
        print("OTA response missing websocket.url", file=sys.stderr)
        return 1

    token = ws_info.get("token") or args.token
    audio_chunks = load_audio_chunks(args.audio_file, args.frame_bytes)
    await send_device_flow(
        ws_url=ws_url,
        device_id=args.device_id,
        token=token,
        detect_text=args.detect_text,
        skip_detect=args.skip_detect,
        audio_chunks=audio_chunks,
        frame_delay_ms=args.frame_delay_ms,
        insecure=args.insecure,
        enable_mcp=args.enable_mcp,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
