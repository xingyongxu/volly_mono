"""/v1/asr — 语音识别接口"""

import time
from fastapi import APIRouter, Request, UploadFile, File
from fastapi.responses import JSONResponse

from core.logger import get_logger
from models.device_config import DeviceConfig
from services.upstream import call_with_fallback, FallbackResponse, get_timeout_for_service
from services.provider_factory import get_asr_provider
from providers.mock import MockASRProvider

logger = get_logger("asr")
router = APIRouter()


def _guess_audio_format(filename: str | None, content_type: str | None) -> str:
    if content_type:
        if "wav" in content_type:
            return "wav"
        if "mpeg" in content_type or "mp3" in content_type:
            return "mp3"
        if "ogg" in content_type or "opus" in content_type:
            return "ogg"

    if filename:
        lower = filename.lower()
        if lower.endswith(".wav"):
            return "wav"
        if lower.endswith(".mp3"):
            return "mp3"
        if lower.endswith(".ogg") or lower.endswith(".opus"):
            return "ogg"

    return "wav"


@router.post("/asr")
async def speech_to_text(
    request: Request,
    audio: UploadFile = File(..., description="音频文件 (PCM 16kHz 16bit)"),
):
    """语音识别，返回识别文本"""
    start = time.time()
    device_config: DeviceConfig = request.state.device_config
    device_id = device_config.device_id

    # 读取音频数据
    audio_data = await audio.read()
    if not audio_data:
        return JSONResponse(
            status_code=400,
            content={"error": "Empty audio data"},
        )

    asr_cfg = device_config.asr_config

    audio_format = _guess_audio_format(audio.filename, audio.content_type)
    codec = "opus" if audio_format == "ogg" else "raw"

    primary = get_asr_provider(asr_cfg.provider)
    fallback = MockASRProvider()

    result = await call_with_fallback(
        primary, fallback,
        {
            "audio": audio_data,
            "language": asr_cfg.language,
            "device_id": device_id,
            "audio_format": audio_format,
            "codec": codec,
        },
        timeout_sec=get_timeout_for_service("asr"),
    )

    if isinstance(result, FallbackResponse):
        logger.error(f"[{device_id}] ASR all providers failed")
        return JSONResponse(
            status_code=503,
            content={"error": "ASR service unavailable", "text": ""},
        )

    latency = int((time.time() - start) * 1000)
    logger.info(
        f"[{device_id}] asr done: "
        f"audio_size={len(audio_data)}, latency={latency}ms, "
        f"text={result[:30]}..."
    )

    return {
        "device_id": device_id,
        "text": result,
        "latency_ms": latency,
    }
