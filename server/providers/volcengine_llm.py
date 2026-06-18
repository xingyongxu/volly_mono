"""火山引擎豆包 LLM 适配器 — ARK API (OpenAI 兼容)"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from core.logger import get_logger
from providers.base import BaseLLMProvider

logger = get_logger("volcengine_llm")

_DEFAULT_ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3"


class VolcengineLLMProvider(BaseLLMProvider):
    """火山引擎豆包大模型 (ARK API).

    ARK API 完全兼容 OpenAI /v1/chat/completions 接口。
    鉴权方式：Bearer token (api_key)。
    """

    name = "volcengine"

    def __init__(
        self,
        api_key: str,
        endpoint: str = "",
        model: str = "doubao-seed-2.0-mini",
    ):
        self.api_key = api_key
        self.endpoint = (endpoint or _DEFAULT_ENDPOINT).rstrip("/")
        self.model = model

    async def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        **kwargs,
    ) -> str | dict:
        """非流式对话。

        如果传入 tools 且模型返回了 tool_calls，返回 dict：
            {"tool_calls": [...], "content": "..."}
        否则返回纯文本 str。
        """
        body = self._build_request_body(messages, tools=tools, stream=False, **kwargs)
        url = f"{self.endpoint}/chat/completions"

        logger.info(
            f"ARK chat start model={self.model} "
            f"messages={len(messages)} tools={len(tools) if tools else 0}"
        )

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                url,
                headers=self._headers(),
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()

        choice = data["choices"][0]
        message = choice["message"]

        # function calling 返回
        tool_calls = message.get("tool_calls")
        if tool_calls:
            logger.info(
                f"ARK chat done model={self.model} "
                f"tool_calls={len(tool_calls)} "
                f"finish_reason={choice.get('finish_reason')}"
            )
            return {
                "tool_calls": tool_calls,
                "content": message.get("content") or "",
            }

        content = message.get("content") or ""
        logger.info(
            f"ARK chat done model={self.model} "
            f"content_len={len(content)} "
            f"finish_reason={choice.get('finish_reason')}"
        )
        return content

    async def chat_stream(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        **kwargs,
    ) -> AsyncIterator[str | dict]:
        """SSE 流式对话。

        逐 chunk yield 文本 (str)。
        如果模型返回 tool_calls，在流结束后 yield 一个 dict:
            {"tool_calls": [...], "content": "..."}
        """
        body = self._build_request_body(messages, tools=tools, stream=True, **kwargs)
        url = f"{self.endpoint}/chat/completions"

        logger.info(
            f"ARK chat_stream start model={self.model} "
            f"messages={len(messages)} tools={len(tools) if tools else 0}"
        )

        # 累积 tool_call 增量（OpenAI SSE 格式分多个 chunk 下发）
        pending_tool_calls: dict[int, dict] = {}  # index -> {id, type, function}
        content_text = ""

        async with httpx.AsyncClient(timeout=60) as client:
            async with client.stream(
                "POST", url, headers=self._headers(), json=body,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue

                    choice = chunk.get("choices", [{}])[0]
                    delta = choice.get("delta", {})

                    # 文本 token
                    text = delta.get("content")
                    if text:
                        content_text += text
                        yield text

                    # tool_call 增量
                    tc_deltas = delta.get("tool_calls")
                    if tc_deltas:
                        for tc_delta in tc_deltas:
                            idx = tc_delta.get("index", 0)
                            if idx not in pending_tool_calls:
                                pending_tool_calls[idx] = {
                                    "id": tc_delta.get("id", ""),
                                    "type": tc_delta.get("type", "function"),
                                    "function": {"name": "", "arguments": ""},
                                }
                            tc = pending_tool_calls[idx]
                            if tc_delta.get("id"):
                                tc["id"] = tc_delta["id"]
                            fn_delta = tc_delta.get("function", {})
                            if fn_delta.get("name"):
                                tc["function"]["name"] += fn_delta["name"]
                            if fn_delta.get("arguments"):
                                tc["function"]["arguments"] += fn_delta["arguments"]

        # 流结束后，如果累积了 tool_calls，yield 出来供调用方处理
        if pending_tool_calls:
            tool_calls = [pending_tool_calls[i] for i in sorted(pending_tool_calls)]
            logger.info(
                f"ARK chat_stream done model={self.model} "
                f"tool_calls={len(tool_calls)} content_len={len(content_text)}"
            )
            yield {"tool_calls": tool_calls, "content": content_text}
        else:
            logger.info(
                f"ARK chat_stream done model={self.model} "
                f"content_len={len(content_text)}"
            )

    async def call(self, request: dict) -> str | dict:
        """统一调用入口，兼容 call_with_fallback。"""
        req = dict(request)
        messages = req.pop("messages", [])
        tools = req.pop("tools", None)
        return await self.chat(messages, tools=tools, **req)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _build_request_body(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        stream: bool = False,
        **kwargs,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": kwargs.get("model") or self.model,
            "messages": messages,
            "stream": stream,
        }
        if kwargs.get("max_tokens"):
            body["max_tokens"] = int(kwargs["max_tokens"])
        if kwargs.get("temperature") is not None:
            body["temperature"] = float(kwargs["temperature"])
        if tools:
            body["tools"] = tools
            body["tool_choice"] = kwargs.get("tool_choice", "auto")
        return body
