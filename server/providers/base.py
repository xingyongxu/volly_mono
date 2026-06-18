"""Provider 抽象基类 — 所有供应商适配器必须实现这些接口"""

from abc import ABC, abstractmethod
from typing import AsyncIterator


class BaseLLMProvider(ABC):
    """LLM 供应商适配器基类"""
    name: str = "base"

    @abstractmethod
    async def chat(self, messages: list[dict], **kwargs) -> str:
        """同步对话，返回完整回复文本"""
        ...

    @abstractmethod
    async def chat_stream(self, messages: list[dict], **kwargs) -> AsyncIterator[str | dict]:
        """流式对话，逐 chunk 返回文本(str)；若触发 tool_calls 则在流末尾 yield dict"""
        ...

    async def call(self, request: dict) -> str:
        """统一调用入口，供 call_with_fallback 使用"""
        req = dict(request)
        messages = req.pop("messages", [])
        return await self.chat(messages, **req)


class BaseTTSProvider(ABC):
    """TTS 供应商适配器基类"""
    name: str = "base"

    @abstractmethod
    async def synthesize(self, text: str, voice_id: str = "default",
                         speed: float = 1.0, **kwargs) -> bytes:
        """文本转语音，返回音频二进制数据（PCM/WAV/MP3）"""
        ...

    async def call(self, request: dict) -> bytes:
        return await self.synthesize(**request)


class BaseASRProvider(ABC):
    """ASR 供应商适配器基类"""
    name: str = "base"

    @abstractmethod
    async def recognize(self, audio: bytes, language: str = "zh",
                        **kwargs) -> str:
        """语音识别，返回识别文本"""
        ...

    async def call(self, request: dict) -> str:
        return await self.recognize(**request)
