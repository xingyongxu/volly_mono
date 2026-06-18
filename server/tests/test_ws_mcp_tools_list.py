#!/usr/bin/env python3
"""Verify `/ws` MCP tools/list discovery and session cache."""

from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import sys
import urllib.error
import urllib.request


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Test /ws MCP tools/list request-response and cache behavior"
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
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification for HTTPS/WSS",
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


def extract_mcp_payload(message: str) -> dict:
    envelope = json.loads(message)
    if envelope.get("type") != "mcp":
        raise ValueError(f"Expected MCP envelope, got: {envelope}")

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


async def recv_json(websocket, timeout: float = 10.0):
    message = await asyncio.wait_for(websocket.recv(), timeout=timeout)
    if isinstance(message, bytes):
        raise ValueError(f"Expected JSON message, got binary frame: {len(message)} bytes")
    parsed = json.loads(message)
    return parsed, message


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
    headers = {
        "Device-Id": args.device_id,
        "Protocol-Version": "1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    ssl_context = None
    if args.insecure and ws_url.startswith("wss://"):
        ssl_context = ssl._create_unverified_context()

    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError(
            "Missing `websockets` package. Install it with `pip install websockets`."
        ) from exc

    demo_tools = build_demo_tools()
    print(f"==> connecting: {ws_url}")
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
            "features": {"mcp": True},
            "audio_params": {
                "format": "opus",
                "sample_rate": 16000,
                "channels": 1,
                "frame_duration": 60,
            },
        }
        print("==> send hello(features.mcp=true)")
        await websocket.send(json.dumps(hello))

        received_hello = False
        server_tools_list_id = None
        while True:
            payload, raw = await recv_json(websocket)
            print("<==", raw)
            if payload.get("type") == "hello":
                received_hello = True
                continue
            if payload.get("type") != "mcp":
                continue

            rpc = extract_mcp_payload(raw)
            if rpc.get("method") == "tools/list":
                server_tools_list_id = rpc.get("id")
                break

        if not received_hello:
            print("Did not receive hello response from server", file=sys.stderr)
            return 1
        if not server_tools_list_id:
            print("Did not receive MCP tools/list request from server", file=sys.stderr)
            return 1

        response = {
            "type": "mcp",
            "payload": {
                "jsonrpc": "2.0",
                "id": server_tools_list_id,
                "result": {"tools": demo_tools},
            },
        }
        print(f"==> send MCP tools/list result, tools={len(demo_tools)}")
        await websocket.send(json.dumps(response))

        verify_request_id = "client-verify-tools-list-1"
        verify_request = {
            "type": "mcp",
            "payload": {
                "jsonrpc": "2.0",
                "id": verify_request_id,
                "method": "tools/list",
                "params": {},
            },
        }
        print("==> request cached tools/list from server")
        await websocket.send(json.dumps(verify_request))

        while True:
            payload, raw = await recv_json(websocket)
            print("<==", raw)
            if payload.get("type") != "mcp":
                continue

            rpc = extract_mcp_payload(raw)
            if rpc.get("id") != verify_request_id:
                continue

            tools = (rpc.get("result") or {}).get("tools") or []
            if tools != demo_tools:
                print(
                    "Cached tools mismatch:\n"
                    f"expected={json.dumps(demo_tools, ensure_ascii=False)}\n"
                    f"actual={json.dumps(tools, ensure_ascii=False)}",
                    file=sys.stderr,
                )
                return 1

            print(f"==> MCP tools/list cache verified, tools={len(tools)}")
            break

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
