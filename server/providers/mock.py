"""Mock 适配器 — 开发/测试用，零 API 消耗"""

import json
import re
import struct
from typing import Any, AsyncIterator

from providers.base import BaseLLMProvider, BaseTTSProvider, BaseASRProvider


class MockLLMProvider(BaseLLMProvider):
    name = "mock"

    async def chat(self, messages: list[dict], **kwargs) -> str | dict:
        reply, tool_calls = self._build_reply(messages, kwargs.get("tools"))
        if tool_calls:
            return {"content": reply, "tool_calls": tool_calls}
        return reply

    async def chat_stream(self, messages: list[dict], **kwargs) -> AsyncIterator[str | dict]:
        reply = await self.chat(messages, **kwargs)
        if isinstance(reply, dict):
            content = str(reply.get("content") or "")
            for char in content:
                yield char
            yield reply
            return

        for char in reply:
            yield char

    def _build_reply(
        self,
        messages: list[dict],
        tools: list[dict] | None,
    ) -> tuple[str, list[dict] | None]:
        last = str(messages[-1]["content"]).strip() if messages else ""
        tool_names = self._extract_tool_names(tools)

        if self._is_farewell(last) and "voice.stop" in tool_names:
            return (
                "下次见，有事再叫老登。",
                [self._tool_call("voice.stop", {})],
            )

        volume = self._extract_volume(last)
        if volume is not None and "speaker.set_volume" in tool_names:
            return (
                f"音量给你调到 {volume} 了。",
                [self._tool_call("speaker.set_volume", {"volume": volume})],
            )

        motion_name = self._extract_motion_name(last)
        if motion_name and "servo.play_motion" in tool_names:
            motion_label = {"wave": "挥手", "nod": "点头", "shake": "摇头"}[motion_name]
            return (
                f"行，给你来个{motion_label}动作。",
                [self._tool_call("servo.play_motion", {"name": motion_name})],
            )

        display_text = self._extract_display_text(last)
        if display_text and "display.show_status" in tool_names:
            return (
                f"已经把“{display_text}”显示出来了。",
                [self._tool_call("display.show_status", {"text": display_text})],
            )

        preview = last[:30] if last else "(空)"
        return (f"[Mock] 收到 {len(messages)} 条消息，最后一句：{preview}", None)

    @staticmethod
    def _extract_tool_names(tools: list[dict] | None) -> set[str]:
        names: set[str] = set()
        if not tools:
            return names
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            fn = tool.get("function") or {}
            name = fn.get("name")
            if isinstance(name, str) and name:
                names.add(name)
        return names

    @staticmethod
    def _tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": f"mock-call-{name.replace('.', '-')}",
            "type": "function",
            "function": {
                "name": name,
                "arguments": json.dumps(arguments, ensure_ascii=False),
            },
        }

    @staticmethod
    def _is_farewell(text: str) -> bool:
        return any(token in text for token in ("再见", "拜拜", "不聊了", "结束对话", "先这样"))

    @staticmethod
    def _extract_volume(text: str) -> int | None:
        if "音量" not in text and "声音" not in text:
            return None
        match = re.search(r"(\d{1,3})", text)
        if match:
            return max(0, min(100, int(match.group(1))))
        if "最大" in text:
            return 100
        if "最小" in text:
            return 0
        if "大" in text:
            return 80
        if "小" in text:
            return 30
        return 50

    @staticmethod
    def _extract_motion_name(text: str) -> str | None:
        if "挥手" in text:
            return "wave"
        if "点头" in text:
            return "nod"
        if "摇头" in text:
            return "shake"
        return None

    @staticmethod
    def _extract_display_text(text: str) -> str | None:
        if "显示" not in text:
            return None
        match = re.search(r"显示[一下成]?[:：]?(.*)", text)
        content = (match.group(1).strip() if match else "").strip("。！! ")
        return content or "好的"


class MockTTSProvider(BaseTTSProvider):
    name = "mock"

    async def synthesize(self, text: str, voice_id: str = "mock",
                         speed: float = 1.0, **kwargs) -> bytes:
        """返回 0.5 秒 16kHz 单声道静音 WAV"""
        sample_rate = 16000
        num_samples = int(sample_rate * 0.5)
        data = b"\x00\x00" * num_samples  # 16-bit silence

        # 最简 WAV header
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + len(data), b"WAVE",
            b"fmt ", 16, 1, 1, sample_rate,
            sample_rate * 2, 2, 16,
            b"data", len(data),
        )
        return header + data


class MockASRProvider(BaseASRProvider):
    name = "mock"

    async def recognize(self, audio: bytes, language: str = "zh",
                        **kwargs) -> str:
        return "这是一条模拟识别结果"
