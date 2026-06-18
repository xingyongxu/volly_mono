"""/v1/tts — 语音合成接口"""

import time
from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

from core.logger import get_logger
from models.device_config import DeviceConfig
from services.provider_factory import get_tts_provider
from services.upstream import call_with_fallback, FallbackResponse, get_timeout_for_service
from providers.mock import MockTTSProvider

logger = get_logger("tts")
router = APIRouter()


class TTSRequest(BaseModel):
    device_id: str
    text: str
    voice_id: str | None = None
    speed: float | None = None


@router.post("/tts")
async def text_to_speech(req: TTSRequest, request: Request):
    """文本转语音，返回音频二进制数据"""
    start = time.time()
    device_config: DeviceConfig = request.state.device_config
    device_id = device_config.device_id

    tts_cfg = device_config.tts_config
    voice_id = req.voice_id or tts_cfg.voice_id
    speed = req.speed or tts_cfg.speed

    primary = get_tts_provider(tts_cfg.provider)
    fallback = MockTTSProvider()

    result = await call_with_fallback(
        primary, fallback,
        {
            "text": req.text,
            "voice_id": voice_id,
            "speed": speed,
            "device_id": device_id,
            "uid": device_id,
        },
        timeout_sec=get_timeout_for_service("tts"),
    )

    if isinstance(result, FallbackResponse):
        # TTS 全部失败，返回空音频
        logger.error(f"[{device_id}] TTS all providers failed")
        return Response(content=b"", media_type="audio/opus", status_code=503)

    latency = int((time.time() - start) * 1000)
    logger.info(
        f"[{device_id}] tts done: "
        f"text_len={len(req.text)}, latency={latency}ms"
    )

    return Response(
        content=result,
        media_type="audio/opus",
        headers={"X-Latency-Ms": str(latency)},
    )
