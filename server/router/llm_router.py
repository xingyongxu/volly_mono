"""LLM 智能路由 — 根据意图分类结果选择最经济的模型"""

import os

from models.device_config import DeviceConfig
from router.intent_classifier import IntentClassifier
from core.logger import get_logger

logger = get_logger("llm_router")


def _force_mock_llm_enabled() -> bool:
    return os.getenv("FORCE_MOCK_LLM", "").strip().lower() in {"1", "true", "yes", "on"}


class LLMRouter:
    """意图 → 模型路由器

    80% 日常对话走免费模型，只有创造力/长上下文场景才用付费模型
    """

    def __init__(self):
        self.classifier = IntentClassifier()

    def route(self, user_input: str, history_len: int,
              device_config: DeviceConfig) -> dict:
        """返回 {"provider": "...", "model": "...", ...}"""

        intent = self.classifier.classify(user_input, history_len)
        llm_cfg = device_config.get_llm_for_intent(intent)

        if _force_mock_llm_enabled():
            logger.warning(
                f"[{device_config.device_id}] FORCE_MOCK_LLM enabled, "
                f"intent={intent}, route_to=mock"
            )
            return {
                "provider": "mock",
                "model": "mock",
                "temperature": llm_cfg.temperature,
                "max_tokens": llm_cfg.max_tokens,
                "intent_category": intent,
                "could_be_local": True,
            }

        logger.info(
            f"[{device_config.device_id}] intent={intent}, "
            f"provider={llm_cfg.provider}, model={llm_cfg.model}"
        )

        # 日志预留字段，V2 边缘进化用
        return {
            "provider": llm_cfg.provider,
            "model": llm_cfg.model,
            "temperature": llm_cfg.temperature,
            "max_tokens": llm_cfg.max_tokens,
            "intent_category": intent,       # V2 边缘进化数据
            "could_be_local": intent == "default",  # V2 下沉候选标记
        }
