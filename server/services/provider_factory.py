"""Provider factory helpers for loading runtime credentials."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from config import PROVIDERS_CONFIG_PATH
from core.logger import get_logger
from providers import ASR_PROVIDERS, LLM_PROVIDERS, TTS_PROVIDERS
from providers.mock import MockASRProvider, MockLLMProvider, MockTTSProvider

logger = get_logger("provider_factory")
_ENV_PATTERN = re.compile(r"^\$\{([^}]+)\}$")


def _resolve_env_value(value: Any) -> Any:
    if isinstance(value, str):
        match = _ENV_PATTERN.match(value)
        if match:
            return os.getenv(match.group(1), "")
        return value
    if isinstance(value, dict):
        return {key: _resolve_env_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_env_value(item) for item in value]
    return value


@lru_cache(maxsize=1)
def load_provider_config() -> dict[str, Any]:
    path = Path(PROVIDERS_CONFIG_PATH)
    if not path.exists():
        logger.warning(f"Providers config not found: {path}")
        return {}

    with open(path, encoding="utf-8") as file:
        raw = yaml.safe_load(file) or {}
    return _resolve_env_value(raw)


def get_asr_provider(provider_name: str):
    """Create an ASR provider instance, falling back to mock when unavailable."""
    normalized = provider_name.lower()
    if normalized == "mock":
        return MockASRProvider()

    provider_configs = load_provider_config()
    provider_cls = ASR_PROVIDERS.get(normalized)
    if provider_cls is None:
        logger.warning(f"Unknown ASR provider {provider_name}, using mock")
        return MockASRProvider()

    try:
        if normalized in {"volcengine", "volcano"}:
            volc_cfg = provider_configs.get("volcengine", {}).get("asr", {})
            app_id = volc_cfg.get("app_id") or os.getenv("VOLC_ASR_APP_ID", "")
            access_token = (
                volc_cfg.get("access_token")
                or os.getenv("VOLC_ASR_ACCESS_TOKEN", "")
                or volc_cfg.get("api_key")
                or os.getenv("VOLC_ASR_API_KEY", "")
            )
            endpoint = volc_cfg.get("endpoint", "")
            cluster = (
                volc_cfg.get("cluster")
                or os.getenv("VOLC_ASR_CLUSTER", "volcengine_input_common")
            )
            if not app_id or not access_token:
                logger.warning("Volcengine ASR credentials missing, using mock")
                return MockASRProvider()
            return provider_cls(
                app_id=app_id,
                access_token=access_token,
                cluster=cluster,
                endpoint=endpoint,
            )

        if normalized == "xunfei":
            xfyun_cfg = provider_configs.get("xunfei", {})
            app_id = xfyun_cfg.get("app_id") or os.getenv("XUNFEI_APP_ID", "")
            api_key = xfyun_cfg.get("api_key") or os.getenv("XUNFEI_API_KEY", "")
            api_secret = (
                xfyun_cfg.get("api_secret") or os.getenv("XUNFEI_API_SECRET", "")
            )
            if not app_id or not api_key or not api_secret:
                logger.warning("Xfyun ASR credentials missing, using mock")
                return MockASRProvider()
            return provider_cls(app_id=app_id, api_key=api_key, api_secret=api_secret)
    except Exception as exc:
        logger.error(f"Failed to build ASR provider {provider_name}: {exc}")

    logger.warning(f"ASR provider {provider_name} is not ready, using mock")
    return MockASRProvider()


def get_tts_provider(provider_name: str):
    """Create a TTS provider instance, falling back to mock when unavailable."""
    normalized = provider_name.lower()
    if normalized == "mock":
        return MockTTSProvider()

    provider_configs = load_provider_config()
    provider_cls = TTS_PROVIDERS.get(normalized)
    if provider_cls is None:
        logger.warning(f"Unknown TTS provider {provider_name}, using mock")
        return MockTTSProvider()

    try:
        if normalized in {"volcengine", "volcano"}:
            volc_cfg = provider_configs.get("volcengine", {}).get("tts", {})
            app_id = (
                volc_cfg.get("app_id")
                or os.getenv("VOLC_TTS_APP_ID", "")
                or os.getenv("VOLC_ASR_APP_ID", "")
            )
            access_token = (
                volc_cfg.get("access_token")
                or os.getenv("VOLC_TTS_ACCESS_TOKEN", "")
                or os.getenv("VOLC_ASR_ACCESS_TOKEN", "")
            )
            endpoint = volc_cfg.get("endpoint", "")
            cluster = (
                volc_cfg.get("cluster")
                or os.getenv("VOLC_TTS_CLUSTER", "volcano_tts")
            )
            sample_rate = int(
                volc_cfg.get("sample_rate")
                or os.getenv("VOLC_TTS_SAMPLE_RATE", "16000")
            )
            default_voice_id = (
                volc_cfg.get("voice_id")
                or os.getenv("VOLC_TTS_VOICE_TYPE", "zh_female_cancan_mars_bigtts")
            )
            opus_frame_ms = int(
                volc_cfg.get("opus_frame_ms")
                or os.getenv("VOLC_TTS_OPUS_FRAME_MS", "20")
            )
            opus_bitrate = int(
                volc_cfg.get("opus_bitrate")
                or os.getenv("VOLC_TTS_OPUS_BITRATE", "24000")
            )
            if not app_id or not access_token:
                logger.warning("Volcengine TTS credentials missing, using mock")
                return MockTTSProvider()
            return provider_cls(
                app_id=app_id,
                access_token=access_token,
                cluster=cluster,
                endpoint=endpoint,
                sample_rate=sample_rate,
                default_voice_id=default_voice_id,
                opus_frame_ms=opus_frame_ms,
                opus_bitrate=opus_bitrate,
            )
    except Exception as exc:
        logger.error(f"Failed to build TTS provider {provider_name}: {exc}")

    logger.warning(f"TTS provider {provider_name} is not ready, using mock")
    return MockTTSProvider()


def get_llm_provider(provider_name: str, model: str = ""):
    """Create an LLM provider instance, falling back to mock when unavailable."""
    normalized = provider_name.lower()
    if normalized == "mock":
        return MockLLMProvider()

    provider_configs = load_provider_config()
    provider_cls = LLM_PROVIDERS.get(normalized)
    if provider_cls is None:
        logger.warning(f"Unknown LLM provider {provider_name}, using mock")
        return MockLLMProvider()

    try:
        if normalized in {"volcengine", "volcano"}:
            volc_cfg = provider_configs.get("volcengine", {}).get("llm", {})
            api_key = (
                volc_cfg.get("api_key")
                or os.getenv("VOLC_LLM_API_KEY", "")
            )
            endpoint = volc_cfg.get("endpoint", "")
            cfg_model = model or volc_cfg.get("model", "") or "doubao-seed-2.0-mini"
            if not api_key:
                logger.warning("Volcengine LLM api_key missing, using mock")
                return MockLLMProvider()
            return provider_cls(
                api_key=api_key,
                endpoint=endpoint,
                model=cfg_model,
            )

        if normalized == "xunfei":
            xf_cfg = provider_configs.get("xunfei", {})
            xf_llm = xf_cfg.get("llm", {})
            app_id = xf_cfg.get("app_id") or os.getenv("XUNFEI_APP_ID", "")
            api_key = xf_cfg.get("api_key") or os.getenv("XUNFEI_API_KEY", "")
            api_secret = xf_cfg.get("api_secret") or os.getenv("XUNFEI_API_SECRET", "")
            if not app_id or not api_key or not api_secret:
                logger.warning("Xunfei LLM credentials missing, using mock")
                return MockLLMProvider()
            return provider_cls(
                app_id=app_id,
                api_key=api_key,
                api_secret=api_secret,
                model=model or xf_llm.get("model", "spark-lite"),
                endpoint=xf_llm.get("endpoint", ""),
            )

        if normalized == "baidu":
            bd_cfg = provider_configs.get("baidu", {})
            bd_llm = bd_cfg.get("llm", {})
            api_key = bd_cfg.get("api_key") or os.getenv("BAIDU_API_KEY", "")
            secret_key = bd_cfg.get("secret_key") or os.getenv("BAIDU_SECRET_KEY", "")
            if not api_key or not secret_key:
                logger.warning("Baidu LLM credentials missing, using mock")
                return MockLLMProvider()
            return provider_cls(
                api_key=api_key,
                secret_key=secret_key,
                model=model or bd_llm.get("model", "ernie-speed"),
            )
    except Exception as exc:
        logger.error(f"Failed to build LLM provider {provider_name}: {exc}")

    logger.warning(f"LLM provider {provider_name} is not ready, using mock")
    return MockLLMProvider()
