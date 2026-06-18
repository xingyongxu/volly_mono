"""百度 ERNIE Speed/Lite LLM 适配器 — 接口定义，实现待补"""

from typing import AsyncIterator
from providers.base import BaseLLMProvider


class ERNIELLMProvider(BaseLLMProvider):
    name = "baidu"

    def __init__(self, api_key: str, secret_key: str,
                 model: str = "ernie-speed"):
        self.api_key = api_key
        self.secret_key = secret_key
        self.model = model
        self._access_token: str | None = None

    async def _refresh_token(self):
        """刷新百度 access_token（有效期 30 天）"""
        # TODO: POST https://aip.baidubce.com/oauth/2.0/token
        raise NotImplementedError("ERNIE._refresh_token() 待实现")

    async def chat(self, messages: list[dict], **kwargs) -> str:
        # TODO: 实现百度 ERNIE API 调用
        raise NotImplementedError("ERNIE.chat() 待实现")

    async def chat_stream(self, messages: list[dict], **kwargs) -> AsyncIterator[str]:
        # TODO: 实现流式返回
        raise NotImplementedError("ERNIE.chat_stream() 待实现")
        yield  # type: ignore
