"""/v1/chat 和 /v1/chat/stream — 对话接口"""

import json
import time
from typing import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel

from core.logger import get_logger
from models.device_config import DeviceConfig
from router.llm_router import LLMRouter
from services.filter import ContentFilter
from services.upstream import call_with_fallback, FallbackResponse, get_timeout_for_service
from providers import LLM_PROVIDERS
from providers.mock import MockLLMProvider

logger = get_logger("chat")
llm_router = LLMRouter()


class ChatRequest(BaseModel):
    device_id: str
    text: str


class ChatResponse(BaseModel):
    device_id: str
    reply: str
    intent: str = ""
    provider: str = ""
    is_fallback: bool = False


router = APIRouter()


def _get_llm_provider(provider_name: str, model: str):
    """根据 provider 名称获取实例（简化版，V1 用 mock 兜底）"""
    provider_cls = LLM_PROVIDERS.get(provider_name)
    if provider_cls is None:
        logger.warning(f"Unknown provider {provider_name}, falling back to mock")
        return MockLLMProvider()
    # 简化：实际应从 providers.yaml 读取凭据
    # V1 阶段直接返回 mock 实例占位
    try:
        if provider_name == "mock":
            return provider_cls()
        # 其他 provider 需要凭据，暂时返回 mock
        logger.info(f"Provider {provider_name} not yet configured, using mock")
        return MockLLMProvider()
    except Exception:
        return MockLLMProvider()


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request):
    """文本对话，返回完整回复"""
    start = time.time()
    device_config: DeviceConfig = request.state.device_config
    memory = request.app.state.memory
    device_id = device_config.device_id

    # 1. 内容过滤 — 入口
    content_filter = ContentFilter(device_config)
    is_blocked, filtered_text = content_filter.filter_input(req.text)
    if is_blocked:
        return ChatResponse(
            device_id=device_id,
            reply=filtered_text,
            intent="blocked",
        )

    # 2. 获取对话历史
    history = await memory.get_history(
        device_config.tenant_id,
        device_id,
        device_config.memory_config.max_turns,
    )
    history_len = len(history) // 2  # 轮数 = 消息数 / 2

    # 3. LLM 智能路由
    route_result = llm_router.route(req.text, history_len, device_config)

    # 4. 构建 messages
    system_prompt = content_filter.build_system_prompt(device_config.system_prompt)
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    messages.append({"role": "user", "content": req.text})

    # 5. 调用 LLM（带超时重试）
    primary = _get_llm_provider(route_result["provider"], route_result["model"])
    fallback = _get_llm_provider("mock", "mock")  # 兜底用 mock

    result = await call_with_fallback(
        primary, fallback,
        {"messages": messages, "max_tokens": route_result["max_tokens"]},
        timeout_sec=get_timeout_for_service("llm"),
    )

    is_fallback = isinstance(result, FallbackResponse)
    reply_text = result.text if is_fallback else str(result)

    # 6. 内容过滤 — 出口
    reply_text = content_filter.filter_output(reply_text)

    # 7. 保存对话记忆
    await memory.add_turn(
        device_config.tenant_id,
        device_id,
        req.text,
        reply_text,
        intent_category=route_result.get("intent_category", ""),
        max_turns=device_config.memory_config.max_turns,
    )

    latency = int((time.time() - start) * 1000)
    logger.info(
        f"[{device_id}] chat done: "
        f"intent={route_result['intent_category']}, "
        f"provider={route_result['provider']}, "
        f"latency={latency}ms, "
        f"fallback={is_fallback}"
    )

    return ChatResponse(
        device_id=device_id,
        reply=reply_text,
        intent=route_result.get("intent_category", ""),
        provider=route_result["provider"],
        is_fallback=is_fallback,
    )


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    """流式对话，SSE 逐句返回

    ESP32 的 HTTP client 原生支持 SSE
    """
    device_config: DeviceConfig = request.state.device_config
    memory = request.app.state.memory
    device_id = device_config.device_id

    # 入口过滤
    content_filter = ContentFilter(device_config)
    is_blocked, filtered_text = content_filter.filter_input(req.text)
    if is_blocked:
        async def blocked_stream():
            yield f"data: {json.dumps({'text': filtered_text, 'done': True}, ensure_ascii=False)}\n\n"
        return StreamingResponse(
            blocked_stream(), media_type="text/event-stream"
        )

    # 获取历史 + 路由
    history = await memory.get_history(
        device_config.tenant_id,
        device_id,
        device_config.memory_config.max_turns,
    )
    history_len = len(history) // 2
    route_result = llm_router.route(req.text, history_len, device_config)

    system_prompt = content_filter.build_system_prompt(device_config.system_prompt)
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    messages.append({"role": "user", "content": req.text})

    provider = _get_llm_provider(route_result["provider"], route_result["model"])

    async def event_generator() -> AsyncIterator[str]:
        full_reply = ""
        try:
            async for chunk in provider.chat_stream(
                messages, max_tokens=route_result["max_tokens"]
            ):
                full_reply += chunk
                yield f"data: {json.dumps({'text': chunk, 'done': False}, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error(f"Stream error: {e}")
            fallback_text = "我想想啊…你再说一次？"
            yield f"data: {json.dumps({'text': fallback_text, 'done': True}, ensure_ascii=False)}\n\n"
            full_reply = fallback_text

        # 流结束
        yield f"data: {json.dumps({'text': '', 'done': True}, ensure_ascii=False)}\n\n"

        # 保存记忆
        filtered_reply = content_filter.filter_output(full_reply)
        await memory.add_turn(
            device_config.tenant_id,
            device_id,
            req.text,
            filtered_reply,
            intent_category=route_result.get("intent_category", ""),
            max_turns=device_config.memory_config.max_turns,
        )
        logger.info(f"[{device_id}] stream done, intent={route_result['intent_category']}")

    return StreamingResponse(
        event_generator(), media_type="text/event-stream"
    )
