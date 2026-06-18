"""意图分类器 — 从 YAML 外部配置加载关键词规则"""

import os
from typing import Optional

import yaml

from config import INTENT_KEYWORDS_PATH
from core.logger import get_logger

logger = get_logger("intent_classifier")


class IntentClassifier:
    """基于关键词规则的意图分类器（V1）

    V2 可升级为"免费模型分类 → 付费模型执行"的两步架构
    """

    def __init__(self, config_path: str | None = None):
        path = config_path or INTENT_KEYWORDS_PATH
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.config = yaml.safe_load(f) or {}
            logger.info(f"Loaded intent config from {path}")
        else:
            logger.warning(f"Intent config not found at {path}, using defaults")
            self.config = self._default_config()

        self.priority_order: list[str] = self.config.get(
            "priority_order", ["knowledge_qa", "deep_conversation", "default"]
        )

    @staticmethod
    def _default_config() -> dict:
        return {
            "deep_conversation": {
                "keywords": ["讲个故事", "编一个", "创作", "写一篇"],
                "context_rules": [
                    {"condition": "history_len > 5", "action": "escalate"}
                ],
            },
            "knowledge_qa": {
                "keywords": ["为什么", "怎么回事", "原理是", "帮我算", "比较一下"],
            },
            "priority_order": ["knowledge_qa", "deep_conversation", "default"],
        }

    def classify(self, user_input: str, history_len: int = 0) -> str:
        """返回意图名：default / deep_conversation / knowledge_qa"""

        # 规则 1：上下文规则（如对话轮次超阈值）
        for intent_name, intent_cfg in self.config.items():
            if intent_name == "priority_order" or not isinstance(intent_cfg, dict):
                continue
            for rule in intent_cfg.get("context_rules", []):
                condition = rule.get("condition", "")
                # 安全地评估简单条件表达式
                try:
                    if self._eval_condition(condition, history_len=history_len):
                        return intent_name
                except Exception:
                    continue

        # 规则 2：关键词匹配（按优先级顺序）
        for intent_name in self.priority_order:
            intent_cfg = self.config.get(intent_name)
            if not isinstance(intent_cfg, dict):
                continue
            keywords = intent_cfg.get("keywords", [])
            if any(kw in user_input for kw in keywords):
                return intent_name

        return "default"

    @staticmethod
    def _eval_condition(condition: str, **variables) -> bool:
        """安全评估简单条件（仅支持 > < >= <= == !=）"""
        # 替换变量
        expr = condition
        for var_name, var_value in variables.items():
            expr = expr.replace(var_name, str(var_value))

        # 仅允许数字和比较运算符
        allowed_chars = set("0123456789 ><=!.")
        if not all(c in allowed_chars for c in expr):
            return False

        try:
            return bool(eval(expr))  # noqa: S307
        except Exception:
            return False
