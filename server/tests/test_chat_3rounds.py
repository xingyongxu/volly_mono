#!/usr/bin/env python3
"""模拟设备 teddy_001 与云端聊 3 轮，最后说再见，将每轮 TTS 音频保存为 WAV 文件。"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import struct
import sys
import wave
from pathlib import Path

try:
    import opuslib
except ImportError:
    print("需要 opuslib: pip install opuslib", file=sys.stderr)
    sys.exit(1)

try:
    import websockets
except ImportError:
    print("需要 websockets: pip install websockets", file=sys.stderr)
    sys.exit(1)

# 服务端下发音频参数（hello 响应中声明）
SERVER_SAMPLE_RATE = 24000
SERVER_CHANNELS = 1

# 对话内容：3 轮 + 再见
MESSAGES = [
    "你好呀，你是谁？",
    "你从哪里来啊？",
    "你要去哪里呀？",
    "再见",
]


def decode_opus_frames_to_wav(opus_frames: list[bytes], sample_rate: int, channels: int) -> bytes:
    """将收集到的 opus 帧解码并写入 WAV 格式的 bytes。"""
    decoder = opuslib.Decoder(sample_rate, channels)
    pcm_data = bytearray()
    for frame in opus_frames:
        # 每帧最多 5760 samples (120ms@48k)，这里按 960 samples (20ms@24k) 尝试
        # opuslib 会自动判断帧大小
        try:
            pcm = decoder.decode(frame, 960)
            pcm_data.extend(pcm)
        except Exception:
            # 尝试更大的 frame_size
            try:
                pcm = decoder.decode(frame, 2880)
                pcm_data.extend(pcm)
            except Exception:
                pass

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm_data))
    return buf.getvalue()


async def do_one_round(
    websocket,
    text: str,
    round_idx: int,
    output_dir: Path,
    mcp_tools: list[dict],
) -> None:
    """执行一轮对话：发送文本 → 收集响应音频 → 保存 WAV。"""
    print(f"\n{'='*50}")
    print(f"  第 {round_idx} 轮: \"{text}\"")
    print(f"{'='*50}")

    # 发送 listen.start
    await websocket.send(json.dumps({"type": "listen", "state": "start", "mode": "manual"}))

    # 发送 listen.detect（模拟本地 ASR 结果）
    await websocket.send(json.dumps({
        "type": "listen",
        "state": "detect",
        "text": text,
    }))

    # 发送 listen.stop
    await websocket.send(json.dumps({"type": "listen", "state": "stop"}))

    # 收集服务端响应
    opus_frames: list[bytes] = []
    stt_text = ""
    tts_texts: list[str] = []
    done = False

    while not done:
        try:
            message = await asyncio.wait_for(websocket.recv(), timeout=30)
        except asyncio.TimeoutError:
            print("  !! 超时等待服务端响应")
            break

        if isinstance(message, bytes):
            opus_frames.append(message)
            continue

        payload = json.loads(message)
        msg_type = payload.get("type")

        if msg_type == "stt":
            stt_text = payload.get("text", "")
            print(f"  <- STT: {stt_text}")
        elif msg_type == "tts":
            state = payload.get("state")
            if state == "sentence_start":
                sentence = payload.get("text", "")
                tts_texts.append(sentence)
                print(f"  <- TTS: {sentence}")
            elif state == "stop":
                done = True
        elif msg_type == "mcp":
            # 处理 MCP tools/list 请求
            rpc = payload.get("payload") or payload
            method = rpc.get("method")
            request_id = rpc.get("id")
            if method == "tools/list":
                response = {
                    "type": "mcp",
                    "payload": {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"tools": mcp_tools},
                    },
                }
                await websocket.send(json.dumps(response))
                print(f"  -> 响应 MCP tools/list (id={request_id})")
            elif method == "tools/call":
                # 模拟工具调用成功
                params = rpc.get("params", {})
                tool_name = params.get("name", "unknown")
                print(f"  <- MCP tools/call: {tool_name}({params.get('arguments', {})})")
                response = {
                    "type": "mcp",
                    "payload": {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"content": [{"type": "text", "text": "ok"}]},
                    },
                }
                await websocket.send(json.dumps(response))
                print(f"  -> 响应 MCP tools/call 成功 (id={request_id})")

    # 保存 WAV
    if opus_frames:
        wav_data = decode_opus_frames_to_wav(opus_frames, SERVER_SAMPLE_RATE, SERVER_CHANNELS)
        wav_path = output_dir / f"round_{round_idx}.wav"
        wav_path.write_bytes(wav_data)
        print(f"  => 保存音频: {wav_path} ({len(opus_frames)} 帧, {len(wav_data)} bytes)")
    else:
        print("  => 无音频帧")


async def main():
    parser = argparse.ArgumentParser(description="模拟 teddy_001 与云端聊 3 轮 + 再见")
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws", help="WebSocket URL")
    parser.add_argument("--device-id", default="teddy_001")
    parser.add_argument("--token", default="dev_token_teddy_001_replace_me")
    parser.add_argument("--output-dir", default=".", help="WAV 文件输出目录")
    parser.add_argument("--insecure", action="store_true", help="跳过 TLS 验证")
    args = parser.parse_args()

    import ssl as _ssl
    ssl_context = None
    if args.insecure and args.server.startswith("wss://"):
        ssl_context = _ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = _ssl.CERT_NONE

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    headers = {
        "Device-Id": args.device_id,
        "Protocol-Version": "1",
        "Authorization": f"Bearer {args.token}",
    }

    # 模拟设备工具
    mcp_tools = [
        {
            "name": "speaker.set_volume",
            "description": "Set speaker output volume",
            "input_schema": {
                "type": "object",
                "properties": {"value": {"type": "integer", "minimum": 0, "maximum": 100}},
                "required": ["value"],
            },
        },
        {
            "name": "voice.stop",
            "description": "Stop the current voice session and end conversation",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
    ]

    print(f"连接: {args.server}")
    print(f"设备: {args.device_id}")
    print(f"输出: {output_dir.resolve()}")

    async with websockets.connect(
        args.server,
        additional_headers=headers,
        ssl=ssl_context,
        open_timeout=10,
        close_timeout=5,
    ) as ws:
        # === Hello 握手 ===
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
        await ws.send(json.dumps(hello))
        print("-> 发送 hello")

        # 等待 hello 响应，同时处理可能先到的 MCP tools/list
        hello_done = False
        while not hello_done:
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            if isinstance(raw, bytes):
                continue
            payload = json.loads(raw)
            if payload.get("type") == "hello":
                print(f"<- hello 响应: session_id={payload.get('session_id')}")
                hello_done = True
            elif payload.get("type") == "mcp":
                rpc = payload.get("payload") or payload
                if rpc.get("method") == "tools/list":
                    response = {
                        "type": "mcp",
                        "payload": {
                            "jsonrpc": "2.0",
                            "id": rpc.get("id"),
                            "result": {"tools": mcp_tools},
                        },
                    }
                    await ws.send(json.dumps(response))
                    print(f"-> 响应 MCP tools/list (id={rpc.get('id')})")

        # 等一下确保 MCP tools/list 也处理完
        await asyncio.sleep(0.5)
        # 消费可能还在排队的 MCP 消息
        try:
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=1)
                if isinstance(raw, bytes):
                    continue
                payload = json.loads(raw)
                if payload.get("type") == "mcp":
                    rpc = payload.get("payload") or payload
                    if rpc.get("method") == "tools/list":
                        response = {
                            "type": "mcp",
                            "payload": {
                                "jsonrpc": "2.0",
                                "id": rpc.get("id"),
                                "result": {"tools": mcp_tools},
                            },
                        }
                        await ws.send(json.dumps(response))
                        print(f"-> 响应 MCP tools/list (id={rpc.get('id')})")
        except asyncio.TimeoutError:
            pass

        # === 逐轮对话 ===
        for idx, text in enumerate(MESSAGES, start=1):
            await do_one_round(ws, text, idx, output_dir, mcp_tools)
            # 轮间短暂等待
            await asyncio.sleep(0.5)

    print(f"\n{'='*50}")
    print("  全部完成！")
    print(f"{'='*50}")


if __name__ == "__main__":
    asyncio.run(main())
