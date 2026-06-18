"""讯飞星火 Lite LLM 适配器 — 接口定义，实现待补"""

from typing import AsyncIterator
from providers.base import BaseLLMProvider


class SparkLLMProvider(BaseLLMProvider):
    name = "xunfei"

    def __init__(self, app_id: str, api_key: str, api_secret: str,
                 model: str = "spark-lite"):
        self.app_id = app_id
        self.api_key = api_key
        self.api_secret = api_secret
        self.model = model

    async def chat(self, messages: list[dict], **kwargs) -> str:
        # TODO: 实现讯飞 WebSocket 协议调用
        raise NotImplementedError("SparkLLM.chat() 待实现")

    async def chat_stream(self, messages: list[dict], **kwargs) -> AsyncIterator[str]:
        # TODO: 实现 WebSocket 流式返回
        raise NotImplementedError("SparkLLM.chat_stream() 待实现")
        yield  # type: ignore
