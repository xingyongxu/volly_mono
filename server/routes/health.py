"""/health — 健康检查"""

import time
from fastapi import APIRouter, Request

from config import VERSION

router = APIRouter()


@router.get("/health")
async def health_check(request: Request):
    """服务存活检测

    设备端每 60 秒 ping 一次 /health，
    不可达时切换到纯离线模式并语音提示
    """
    start_time = getattr(request.app.state, "start_time", time.time())
    device_store = getattr(request.app.state, "device_store", None)
    active_devices = device_store.active_count if device_store else 0

    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - start_time),
        "active_devices": active_devices,
        "version": VERSION,
    }
