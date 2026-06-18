"""路由注册 — API 版本管理"""

from fastapi import APIRouter

from routes.app_api import router as app_api_router
from routes.chat import router as chat_router
from routes.tts import router as tts_router
from routes.asr import router as asr_router
from routes.device import router as device_router
from routes.health import router as health_router
from routes.device_session import router as device_session_router
from routes.motion import router as motion_router

# /v1/ 路由 — 永不删除，已出货设备的固件依赖此版本
v1_router = APIRouter(tags=["v1"])
v1_router.include_router(chat_router)
v1_router.include_router(tts_router)
v1_router.include_router(asr_router)
v1_router.include_router(device_router)
v1_router.include_router(motion_router)
v1_router.include_router(app_api_router)

# /health 不带版本前缀
__all__ = ["v1_router", "health_router", "device_session_router"]
