"""Pydantic 设备配置校验模型"""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional


class LLMConfig(BaseModel):
    provider: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 512


class TTSConfig(BaseModel):
    provider: str
    voice_id: str = "zh_female_cancan_mars_bigtts"
    speed: float = 1.0


class ASRConfig(BaseModel):
    provider: str
    language: str = "zh"


class MemoryConfig(BaseModel):
    max_turns: int = 20
    persist_interval_sec: int = 300


class ContentFilterConfig(BaseModel):
    enabled: bool = True
    max_response_length: int = 200
    block_keywords: list[str] = []


class LLMRoutingEntry(BaseModel):
    provider: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 512


class LLMRouting(BaseModel):
    default: LLMRoutingEntry = Field(..., description="免费模型配置（80%日常对话）")
    deep_conversation: LLMRoutingEntry = Field(..., description="付费模型配置（创造力/长上下文）")
    knowledge_qa: Optional[LLMRoutingEntry] = None


class DeviceConfig(BaseModel):
    """单台设备的完整配置，对应 devices/device_xxx.json"""

    tenant_id: str = "tenant_default"
    device_id: str
    device_name: str = ""
    device_token: str
    system_prompt: str

    # 全局默认 LLM（向后兼容，llm_routing 优先级更高）
    llm_config: LLMConfig = Field(..., description="全局默认 LLM，无路由时 fallback")

    # 智能路由（可选，V1 可不配）
    llm_routing: Optional[LLMRouting] = None

    tts_config: TTSConfig
    asr_config: ASRConfig
    memory_config: MemoryConfig = MemoryConfig()
    content_filter: ContentFilterConfig = ContentFilterConfig()

    # 灰度部署分组
    group: str = Field(default="stable", description="canary / beta / stable")

    # V2+ 预留
    owner_user_id: Optional[str] = None

    def get_llm_for_intent(self, intent: str) -> LLMRoutingEntry | LLMConfig:
        """根据意图获取对应的 LLM 配置，无路由时退化为 llm_config"""
        if self.llm_routing:
            mapping = {
                "deep_conversation": self.llm_routing.deep_conversation,
                "knowledge_qa": self.llm_routing.knowledge_qa,
                "default": self.llm_routing.default,
            }
            result = mapping.get(intent)
            if result:
                return result
        return self.llm_config
