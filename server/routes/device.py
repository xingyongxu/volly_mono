"""/v1/device — 设备管理 + Token 轮转"""

import secrets
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core.logger import get_logger

logger = get_logger("device")
router = APIRouter()


@router.get("/device/{device_id}")
async def get_device_info(device_id: str, request: Request):
    """获取设备配置信息（脱敏）"""
    device_store = request.app.state.device_store
    config = device_store.get_device(device_id)

    if not config:
        return JSONResponse(status_code=404, content={"error": "Device not found"})

    # 返回脱敏信息（不暴露 token）
    return {
        "device_id": config.device_id,
        "group": config.group,
        "llm_provider": config.llm_config.provider,
        "has_routing": config.llm_routing is not None,
        "tts_provider": config.tts_config.provider,
        "asr_provider": config.asr_config.provider,
        "memory_max_turns": config.memory_config.max_turns,
        "content_filter_enabled": config.content_filter.enabled,
    }


@router.get("/device")
async def list_devices(request: Request):
    """列出所有设备"""
    device_store = request.app.state.device_store
    return {"devices": device_store.list_devices(), "total": device_store.active_count}


class RotateTokenRequest(BaseModel):
    device_id: str


@router.post("/device/{device_id}/rotate_token")
async def rotate_token(device_id: str, request: Request):
    """Token 轮转 — 管理员操作"""
    device_store = request.app.state.device_store
    config = device_store.get_device(device_id)

    if not config:
        return JSONResponse(status_code=404, content={"error": "Device not found"})

    new_token = secrets.token_urlsafe(32)
    success = device_store.update_token(device_id, new_token)

    if not success:
        return JSONResponse(status_code=500, content={"error": "Token rotation failed"})

    logger.info(f"Token rotated for {device_id}")
    return {
        "device_id": device_id,
        "new_token": new_token,
        "message": "Token rotated successfully. Update device firmware.",
    }


@router.delete("/device/{device_id}/history")
async def clear_history(device_id: str, request: Request):
    """清空设备对话历史"""
    device_store = request.app.state.device_store
    memory = request.app.state.memory
    config = device_store.get_device(device_id)
    if not config:
        return JSONResponse(status_code=404, content={"error": "Device not found"})
    await memory.clear_history(config.tenant_id, device_id)
    return {"device_id": device_id, "message": "History cleared"}
