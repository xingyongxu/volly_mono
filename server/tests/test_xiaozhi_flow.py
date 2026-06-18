#!/usr/bin/env python3
"""Minimal Xiaozhi HTTPS + WSS flow tester."""

from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import sys
import urllib.error
import urllib.request


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test Xiaozhi OTA + WSS flow")
    parser.add_argument(
        "--base-url",
        default="https://115.190.199.42",
        help="Base HTTPS URL for /ota, e.g. https://115.190.199.42",
    )
    parser.add_argument(
        "--device-id",
        default="teddy_001",
        help="Device ID header/body value",
    )
    parser.add_argument(
        "--token",
        default="dev_token_teddy_001_replace_me",
        help="Fallback token when /ota does not return one",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification for https/wss",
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
    try:
        with urllib.request.urlopen(request, context=context, timeout=10) as response:
            body = response.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OTA failed: HTTP {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OTA failed: {exc}") from exc


async def run_ws_flow(ws_url: str, device_id: str, token: str, insecure: bool) -> None:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError(
            "Missing `websockets` package. Install it with `pip install websockets`."
        ) from exc

    extra_headers = {
        "Device-Id": device_id,
        "Protocol-Version": "1",
    }
    if token:
        extra_headers["Authorization"] = f"Bearer {token}"

    ssl_context = None
    if insecure and ws_url.startswith("wss://"):
        ssl_context = ssl._create_unverified_context()

    print(f"\n==> Connecting WebSocket: {ws_url}")
    async with websockets.connect(
        ws_url,
        additional_headers=extra_headers,
        ssl=ssl_context,
        open_timeout=10,
        close_timeout=5,
    ) as websocket:
        await websocket.send(
            json.dumps(
                {
                    "type": "hello",
                    "version": 1,
                    "features": {"mcp": False},
                    "transport": "websocket",
                    "audio_params": {
                        "format": "opus",
                        "sample_rate": 16000,
                        "channels": 1,
                        "frame_duration": 60,
                    },
                }
            )
        )
        print("<== hello:", await websocket.recv())

        await websocket.send(
            json.dumps(
                {
                    "type": "listen",
                    "state": "start",
                    "mode": "manual",
                }
            )
        )
        print("==> listen.start sent")

        await websocket.send(b"fake-opus-frame-1")
        await websocket.send(b"fake-opus-frame-2")
        print("==> 2 binary frames sent")

        await websocket.send(json.dumps({"type": "listen", "state": "stop"}))
        print("==> listen.stop sent")

        while True:
            try:
                message = await asyncio.wait_for(websocket.recv(), timeout=5)
            except asyncio.TimeoutError:
                print("!! Timeout waiting for more server messages")
                break

            if isinstance(message, bytes):
                print(f"<== binary audio: {len(message)} bytes")
                continue

            print("<== json:", message)
            try:
                payload = json.loads(message)
            except json.JSONDecodeError:
                continue

            if payload.get("type") == "tts" and payload.get("state") == "stop":
                print("==> Flow completed")
                break


async def main() -> int:
    args = parse_args()
    print(f"==> Requesting OTA from: {args.base_url.rstrip('/')}/ota")
    ota = fetch_ota(args.base_url, args.device_id, args.insecure)
    print(json.dumps(ota, ensure_ascii=False, indent=2))

    ws_info = ota.get("websocket") or {}
    ws_url = ws_info.get("url")
    if not ws_url:
        print("!! OTA response has no websocket.url", file=sys.stderr)
        return 1
    if not args.base_url.startswith("https://"):
        print("!! This script is intended to verify HTTPS + WSS.", file=sys.stderr)
        print("!! Use an https:// base URL or adjust the script for plain HTTP.", file=sys.stderr)
        return 1
    if not ws_url.startswith("wss://"):
        print(f"!! Expected OTA to return a wss:// URL, got: {ws_url}", file=sys.stderr)
        print("!! Check nginx TLS and forwarded proto configuration.", file=sys.stderr)
        return 1

    token = ws_info.get("token") or args.token
    await run_ws_flow(ws_url, args.device_id, token, args.insecure)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
