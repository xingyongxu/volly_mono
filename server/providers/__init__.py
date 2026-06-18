"""Provider 注册表 — 根据配置名称获取对应的 Provider 实例"""

from providers.base import BaseLLMProvider, BaseTTSProvider, BaseASRProvider
from providers.volcengine_llm import VolcengineLLMProvider
from providers.volcengine_tts import VolcengineTTSProvider
from providers.volcengine_asr import VolcengineASRProvider
from providers.spark import SparkLLMProvider
from providers.xfyun_tts import XfyunTTSProvider
from providers.xfyun_asr import XfyunASRProvider
from providers.ernie import ERNIELLMProvider
from providers.baidu_tts import BaiduTTSProvider
from providers.mock import MockLLMProvider, MockTTSProvider, MockASRProvider

# 注册表：provider name → class
LLM_PROVIDERS: dict[str, type[BaseLLMProvider]] = {
    "volcengine": VolcengineLLMProvider,
    "xunfei": SparkLLMProvider,
    "baidu": ERNIELLMProvider,
    "mock": MockLLMProvider,
}

TTS_PROVIDERS: dict[str, type[BaseTTSProvider]] = {
    "volcengine": VolcengineTTSProvider,
    "volcano": VolcengineTTSProvider,  # 别名兼容
    "xunfei": XfyunTTSProvider,
    "baidu": BaiduTTSProvider,
    "mock": MockTTSProvider,
}

ASR_PROVIDERS: dict[str, type[BaseASRProvider]] = {
    "volcengine": VolcengineASRProvider,
    "volcano": VolcengineASRProvider,
    "xunfei": XfyunASRProvider,
    "mock": MockASRProvider,
}
