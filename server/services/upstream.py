"""超时重试与容错 — call_with_fallback()"""

import asyncio
from typing import Any

from providers.base import BaseLLMProvider, BaseTTSProvider, BaseASRProvider
from core.logger import get_logger
from config import LLM_TIMEOUT, TTS_TIMEOUT, ASR_TIMEOUT

logger = get_logger("upstream")


class FallbackResponse:
    """所有 Provider 都失败时的兜底回复"""

    def __init__(self, text: str = "我想想啊…你再说一次？"):
        self.text = text
        self.is_fallback = True


async def call_with_fallback(
    primary,
    fallback,
    request: dict,
    timeout_sec: float = LLM_TIMEOUT,
) -> Any:
    """带超时 + 自动重试 + fallback 的上游调用

    主选 → 重试 → 备选，共 3 次机会
    全部失败返回 FallbackResponse
    """
    providers = [primary, primary, fallback]

    for i, provider in enumerate(providers):
        attempt = "primary" if i < 2 else "fallback"
        try:
            result = await asyncio.wait_for(
                provider.call(request),
                timeout=timeout_sec,
            )
            return result

        except asyncio.TimeoutError:
            logger.warning(
                f"{provider.name} timeout after {timeout_sec}s "
                f"(attempt={attempt}, round={i+1}/3)"
            )
        except Exception as e:
            logger.error(
                f"{provider.name} error: {e} "
                f"(attempt={attempt}, round={i+1}/3)"
            )

    # 三次机会全部用尽
    logger.error("All providers failed, returning fallback response")
    return FallbackResponse()


def get_timeout_for_service(service_type: str) -> float:
    """根据服务类型返回超时秒数"""
    return {
        "llm": LLM_TIMEOUT,
        "tts": TTS_TIMEOUT,
        "asr": ASR_TIMEOUT,
    }.get(service_type, LLM_TIMEOUT)
