"""MiniApp admin/user management API."""

from __future__ import annotations

import secrets
import sqlite3
from typing import Iterable
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.logger import get_logger
from models.app_user import AppUser, AppUserProfile
from services.app_auth import AppAuthService, get_current_app_user, require_admin_user
from routes.device_session import _execute_mcp_tool_call

logger = get_logger("app_api")
router = APIRouter(prefix="/app", tags=["app"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class MotionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field(default="", max_length=200)
    keyframes: list[dict]


class MotionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=200)
    keyframes: list[dict] | None = None


class MotionBindRequest(BaseModel):
    device_ids: list[str] = Field(..., min_length=1)


class MotionSyncRequest(BaseModel):
    device_ids: list[str] | None = None


class DeviceOwnerUpdateRequest(BaseModel):
    owner_user_id: str | None = None


class DeviceLLMConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    provider: str | None = Field(default=None, min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)


class DeviceTTSConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    provider: str | None = Field(default=None, min_length=1, max_length=64)
    voice_id: str | None = Field(default=None, min_length=1, max_length=128)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


class DeviceASRConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    provider: str | None = Field(default=None, min_length=1, max_length=64)
    language: str | None = Field(default=None, min_length=1, max_length=32)


class DeviceMemoryConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    max_turns: int | None = Field(default=None, ge=1, le=200)
    persist_interval_sec: int | None = Field(default=None, ge=1, le=86400)


class DeviceContentFilterConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    enabled: bool | None = None
    max_response_length: int | None = Field(default=None, ge=1, le=2000)
    block_keywords: list[str] | None = None


class DeviceLLMRoutingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    default: DeviceLLMConfigUpdateRequest | None = None
    deep_conversation: DeviceLLMConfigUpdateRequest | None = None
    knowledge_qa: DeviceLLMConfigUpdateRequest | None = None


class DeviceConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    device_name: str | None = Field(default=None, max_length=64)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=4000)
    group: Literal['canary', 'beta', 'stable'] | None = None
    llm_config: DeviceLLMConfigUpdateRequest | None = None
    llm_routing: DeviceLLMRoutingUpdateRequest | None = None
    tts_config: DeviceTTSConfigUpdateRequest | None = None
    asr_config: DeviceASRConfigUpdateRequest | None = None
    memory_config: DeviceMemoryConfigUpdateRequest | None = None
    content_filter: DeviceContentFilterConfigUpdateRequest | None = None


@router.post('/auth/login')
async def app_login(req: LoginRequest, request: Request):
    auth_service: AppAuthService = request.app.state.app_auth_service
    result = auth_service.authenticate(req.username, req.password)
    if result is None:
        return JSONResponse(status_code=401, content={"error": "Invalid username or password"})

    user, access_token = result
    return {
        "access_token": access_token,
        "user": _build_user_payload(user, request),
    }


@router.get('/auth/me')
async def app_me(request: Request, user: AppUser = Depends(get_current_app_user)):
    return {"user": _build_user_payload(user, request)}


@router.post('/auth/logout')
async def app_logout(request: Request, user: AppUser = Depends(get_current_app_user)):
    auth_service: AppAuthService = request.app.state.app_auth_service
    token = getattr(request.state, 'app_access_token', '')
    if token:
        auth_service.logout(token)
    return {"ok": True, "user_id": user.user_id}


@router.get('/dashboard')
async def get_dashboard(request: Request, user: AppUser = Depends(get_current_app_user)):
    device_store = request.app.state.device_store
    motion_store = request.app.state.motion_store
    connected_device_sessions = request.app.state.connected_device_sessions

    visible_devices = _get_visible_devices(user, device_store)
    online_ids = set(connected_device_sessions.keys())
    accessible_device_ids = {device.device_id for device in visible_devices}
    visible_motions = _get_visible_motions(user, motion_store, accessible_device_ids)

    return {
        "profile": _build_user_payload(user, request),
        "role": user.role,
        "stats": {
            "visible_device_total": len(visible_devices),
            "owned_device_total": len(device_store.get_device_ids_by_owner(user.user_id)),
            "online_device_total": sum(1 for device in visible_devices if device.device_id in online_ids),
            "motion_total": len(visible_motions),
            "connected_motion_total": sum(1 for motion in visible_motions if motion.get('bound_device_ids')),
        },
        "recent_devices": [
            _serialize_device_summary(request, device)
            for device in visible_devices[:4]
        ],
        "quick_actions": [
            {"title": "设备总览", "page": "/pages/devices/index"},
            {"title": "动作编排", "page": "/pages/motions/index"},
            {"title": "账号权限", "page": "/pages/profile/index"},
        ],
        "capability_hints": _build_capability_hints(user),
    }


@router.get('/users')
async def list_app_users(request: Request, user: AppUser = Depends(require_admin_user)):
    auth_service: AppAuthService = request.app.state.app_auth_service
    device_store = request.app.state.device_store
    users = []
    for item in auth_service.list_users(user.tenant_id):
        payload = AppUserProfile.from_user(item).model_dump()
        payload['owned_device_count'] = len(device_store.get_device_ids_by_owner(item.user_id, item.tenant_id))
        users.append(payload)
    return {"users": users, "current_user_id": user.user_id}


@router.get('/devices')
async def list_devices(request: Request, user: AppUser = Depends(get_current_app_user)):
    visible_devices = _get_visible_devices(user, request.app.state.device_store)
    return {
        "devices": [_serialize_device_summary(request, device) for device in visible_devices],
        "total": len(visible_devices),
        "scope": "all" if user.role == 'admin' else 'owned',
    }


@router.get('/devices/{device_id}')
async def get_device_detail(device_id: str, request: Request, user: AppUser = Depends(get_current_app_user)):
    device = _require_accessible_device(request, user, device_id)
    return _serialize_device_detail(request, device)


@router.patch('/devices/{device_id}')
async def update_device_config(
    device_id: str,
    req: DeviceConfigUpdateRequest,
    request: Request,
    user: AppUser = Depends(require_admin_user),
):
    device_store = request.app.state.device_store
    device = _require_accessible_device(request, user, device_id)
    updates = req.model_dump(exclude_unset=True)
    if not updates:
        return JSONResponse(status_code=400, content={"error": "No device config changes provided"})

    if 'device_name' in updates and updates['device_name'] is not None:
        updates['device_name'] = updates['device_name'].strip()
    if 'system_prompt' in updates and updates['system_prompt'] is not None:
        updates['system_prompt'] = updates['system_prompt'].strip()
        if not updates['system_prompt']:
            return JSONResponse(status_code=400, content={"error": "System prompt cannot be empty"})
    if 'content_filter' in updates and isinstance(updates['content_filter'], dict):
        block_keywords = updates['content_filter'].get('block_keywords')
        if block_keywords is not None:
            updates['content_filter']['block_keywords'] = [
                keyword.strip() for keyword in block_keywords if keyword.strip()
            ]

    try:
        updated = device_store.update_device_config(
            device_id,
            updates,
            tenant_id=device.tenant_id,
        )
    except ValidationError as exc:
        return JSONResponse(status_code=400, content={"error": "Invalid device config", "details": exc.errors()})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    if updated is None:
        return JSONResponse(status_code=404, content={"error": "Device not found"})

    logger.info(f"Device config updated device={device_id} fields={sorted(updates.keys())}")
    return _serialize_device_detail(request, updated)


@router.patch('/devices/{device_id}/owner')
async def update_device_owner(
    device_id: str,
    req: DeviceOwnerUpdateRequest,
    request: Request,
    user: AppUser = Depends(require_admin_user),
):
    _ = user
    device_store = request.app.state.device_store
    auth_service: AppAuthService = request.app.state.app_auth_service

    device = device_store.get_device(device_id)
    if device is None:
        return JSONResponse(status_code=404, content={"error": "Device not found"})

    owner_user_id = req.owner_user_id.strip() if req.owner_user_id else None
    if owner_user_id and auth_service.get_user_by_id(owner_user_id) is None:
        return JSONResponse(status_code=400, content={"error": "Owner user not found"})

    updated = device_store.set_owner(device_id, owner_user_id)
    if updated is None:
        return JSONResponse(status_code=500, content={"error": "Device owner update failed"})

    logger.info(f"Device owner updated device={device_id} owner={owner_user_id}")
    return _serialize_device_detail(request, updated)


@router.post('/devices/{device_id}/rotate_token')
async def rotate_device_token(device_id: str, request: Request, user: AppUser = Depends(require_admin_user)):
    _ = user
    device_store = request.app.state.device_store
    device = device_store.get_device(device_id)
    if device is None:
        return JSONResponse(status_code=404, content={"error": "Device not found"})

    new_token = secrets.token_urlsafe(32)
    success = device_store.update_token(device_id, new_token)
    if not success:
        return JSONResponse(status_code=500, content={"error": "Token rotation failed"})

    return {
        "device_id": device_id,
        "new_token": new_token,
        "message": "Token rotated successfully",
    }


@router.get('/motions')
async def list_motions(request: Request, user: AppUser = Depends(get_current_app_user)):
    motion_store = request.app.state.motion_store
    accessible_device_ids = _get_accessible_device_ids(user, request.app.state.device_store)
    motions = _get_visible_motions(user, motion_store, accessible_device_ids)
    return {
        "motions": [_serialize_motion(motion_store, motion, accessible_device_ids) for motion in motions],
        "total": len(motions),
    }


@router.get('/motions/{motion_id}')
async def get_motion_detail(motion_id: int, request: Request, user: AppUser = Depends(get_current_app_user)):
    motion_store = request.app.state.motion_store
    motion = motion_store.get_motion(motion_id, user.tenant_id)
    if motion is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    accessible_device_ids = _get_accessible_device_ids(user, request.app.state.device_store)
    if user.role != 'admin' and not set(motion_store.get_bound_devices(motion_id, user.tenant_id)).intersection(accessible_device_ids):
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    return _serialize_motion(motion_store, motion, accessible_device_ids)


@router.post('/motions')
async def create_motion(req: MotionCreateRequest, request: Request, user: AppUser = Depends(require_admin_user)):
    motion_store = request.app.state.motion_store
    try:
        motion = motion_store.create_motion(
            name=req.name.strip(),
            description=req.description.strip(),
            keyframes=req.keyframes,
            tenant_id=user.tenant_id,
            created_by_user_id=user.user_id,
        )
    except sqlite3.IntegrityError:
        return JSONResponse(status_code=409, content={"error": "Motion name already exists"})
    return _serialize_motion(motion_store, motion, None)


@router.patch('/motions/{motion_id}')
async def update_motion(motion_id: int, req: MotionUpdateRequest, request: Request, user: AppUser = Depends(require_admin_user)):
    motion_store = request.app.state.motion_store
    motion = motion_store.get_motion(motion_id, user.tenant_id)
    if motion is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    updates = req.model_dump(exclude_none=True)
    if 'name' in updates:
        updates['name'] = updates['name'].strip()
    if 'description' in updates:
        updates['description'] = updates['description'].strip()

    try:
        updated = motion_store.update_motion(motion_id, tenant_id=user.tenant_id, **updates)
    except sqlite3.IntegrityError:
        return JSONResponse(status_code=409, content={"error": "Motion name already exists"})
    return _serialize_motion(motion_store, updated, None)


@router.delete('/motions/{motion_id}')
async def delete_motion(motion_id: int, request: Request, user: AppUser = Depends(require_admin_user)):
    motion_store = request.app.state.motion_store
    motion = motion_store.get_motion(motion_id, user.tenant_id)
    if motion is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})
    motion_store.delete_motion(motion_id, user.tenant_id)
    return {"deleted": True, "motion_id": motion_id}


@router.post('/motions/{motion_id}/bindings')
async def bind_motion(motion_id: int, req: MotionBindRequest, request: Request, user: AppUser = Depends(get_current_app_user)):
    motion_store = request.app.state.motion_store
    device_store = request.app.state.device_store
    motion = motion_store.get_motion(motion_id, user.tenant_id)
    if motion is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    device_ids = sorted({device_id.strip() for device_id in req.device_ids if device_id.strip()})
    if not device_ids:
        return JSONResponse(status_code=400, content={"error": "No valid device ids"})

    _ensure_devices_accessible(user, device_store, device_ids)
    invalid_device_ids = [device_id for device_id in device_ids if device_store.get_device(device_id) is None]
    if invalid_device_ids:
        return JSONResponse(status_code=400, content={"error": "Invalid device ids", "device_ids": invalid_device_ids})

    added = motion_store.bind_motion_to_devices(motion_id, device_ids, user.tenant_id)
    return {
        "motion_id": motion_id,
        "added_bindings": added,
        "bound_device_ids": motion_store.get_bound_devices(motion_id, user.tenant_id),
    }


@router.delete('/motions/{motion_id}/bindings/{device_id}')
async def unbind_motion(motion_id: int, device_id: str, request: Request, user: AppUser = Depends(get_current_app_user)):
    motion_store = request.app.state.motion_store
    device_store = request.app.state.device_store
    if motion_store.get_motion(motion_id, user.tenant_id) is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    _ensure_devices_accessible(user, device_store, [device_id])
    removed = motion_store.unbind_motion_from_device(motion_id, device_id, user.tenant_id)
    if not removed:
        return JSONResponse(status_code=404, content={"error": "Binding not found"})
    return {"motion_id": motion_id, "device_id": device_id, "removed": True}


@router.post('/motions/{motion_id}/sync')
async def sync_motion(motion_id: int, req: MotionSyncRequest, request: Request, user: AppUser = Depends(get_current_app_user)):
    motion_store = request.app.state.motion_store
    motion = motion_store.get_motion(motion_id, user.tenant_id)
    if motion is None:
        return JSONResponse(status_code=404, content={"error": "Motion not found"})

    device_store = request.app.state.device_store
    connected_device_sessions = request.app.state.connected_device_sessions
    accessible_device_ids = _get_accessible_device_ids(user, device_store)

    target_device_ids = req.device_ids or motion_store.get_bound_devices(motion_id, user.tenant_id)
    if user.role != 'admin':
        target_device_ids = [device_id for device_id in target_device_ids if device_id in accessible_device_ids]
    if not target_device_ids:
        return JSONResponse(status_code=400, content={"error": "No accessible bound devices for this motion"})

    results = []
    for device_id in target_device_ids:
        connection = connected_device_sessions.get(device_id)
        if not connection:
            results.append({"device_id": device_id, "status": "offline"})
            continue

        result = await _execute_mcp_tool_call(
            connection['websocket'],
            connection['session'],
            'servo.register_motion',
            {
                'name': motion['name'],
                'keyframes': motion['keyframes'],
            },
        )
        results.append({
            'device_id': device_id,
            'status': 'failed' if result.get('error') else 'synced',
            'result': result,
        })

    return {
        'motion_id': motion_id,
        'motion_name': motion['name'],
        'results': results,
    }


def _get_visible_devices(user: AppUser, device_store) -> list:
    devices = list(device_store.list_device_configs(tenant_id=user.tenant_id))
    if user.role == 'admin':
        return devices
    return [device for device in devices if device.owner_user_id == user.user_id]



def _get_accessible_device_ids(user: AppUser, device_store) -> set[str]:
    return {device.device_id for device in _get_visible_devices(user, device_store)}



def _get_visible_motions(user: AppUser, motion_store, accessible_device_ids: set[str]) -> list[dict]:
    motions = motion_store.list_motions(user.tenant_id)
    if user.role == 'admin':
        return motions

    visible = []
    for motion in motions:
        bound_device_ids = set(motion_store.get_bound_devices(motion['id'], user.tenant_id))
        if bound_device_ids.intersection(accessible_device_ids):
            visible.append(motion)
    return visible



def _ensure_devices_accessible(user: AppUser, device_store, device_ids: Iterable[str]) -> None:
    if user.role == 'admin':
        return

    allowed = _get_accessible_device_ids(user, device_store)
    denied = [device_id for device_id in device_ids if device_id not in allowed]
    if denied:
        raise HTTPException(status_code=403, detail=f'Device access denied: {", ".join(sorted(denied))}')



def _require_accessible_device(request: Request, user: AppUser, device_id: str):
    device_store = request.app.state.device_store
    device = device_store.get_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail='Device not found')
    if device.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail='Device not found')
    if user.role != 'admin' and device.owner_user_id != user.user_id:
        raise HTTPException(status_code=403, detail='Device access denied')
    return device



def _build_user_payload(user: AppUser, request: Request) -> dict:
    device_store = request.app.state.device_store
    payload = AppUserProfile.from_user(user).model_dump()
    payload['owned_device_count'] = len(device_store.get_device_ids_by_owner(user.user_id, user.tenant_id))
    return payload



def _serialize_device_summary(request: Request, config) -> dict:
    auth_service: AppAuthService = request.app.state.app_auth_service
    owner = auth_service.get_user_by_id(config.owner_user_id) if config.owner_user_id else None
    online = config.device_id in request.app.state.connected_device_sessions
    return {
        'device_id': config.device_id,
        'group': config.group,
        'owner_user_id': config.owner_user_id,
        'owner_display_name': owner.display_name if owner else None,
        'llm_provider': config.llm_config.provider,
        'has_routing': config.llm_routing is not None,
        'online': online,
    }



def _serialize_device_detail(request: Request, config) -> dict:
    base = _serialize_device_summary(request, config)
    return {
        **base,
        'device_name': config.device_name,
        'system_prompt': config.system_prompt,
        'llm_config': config.llm_config.model_dump(),
        'llm_routing': config.llm_routing.model_dump(exclude_none=True) if config.llm_routing else None,
        'tts_config': config.tts_config.model_dump(),
        'asr_config': config.asr_config.model_dump(),
        'memory_config': config.memory_config.model_dump(),
        'content_filter': config.content_filter.model_dump(),
        'tts_provider': config.tts_config.provider,
        'asr_provider': config.asr_config.provider,
        'memory_max_turns': config.memory_config.max_turns,
        'content_filter_enabled': config.content_filter.enabled,
        'system_prompt_preview': config.system_prompt[:120],
        'accessible_actions': [
            'update_config',
            'rotate_token',
            'update_owner',
            'view_motions',
        ] if getattr(request.state, 'app_user', None) and request.state.app_user.role == 'admin' else [
            'view_motions',
        ],
    }



def _serialize_motion(motion_store, motion: dict | None, accessible_device_ids: set[str] | None) -> dict:
    if motion is None:
        raise HTTPException(status_code=404, detail='Motion not found')

    bound_device_ids = motion_store.get_bound_devices(motion['id'], motion['tenant_id'])
    visible_bound_device_ids = bound_device_ids
    if accessible_device_ids is not None:
        visible_bound_device_ids = [device_id for device_id in bound_device_ids if device_id in accessible_device_ids]
    return {
        **motion,
        'bound_device_ids': visible_bound_device_ids,
        'total_bound_devices': len(bound_device_ids),
    }



def _build_capability_hints(user: AppUser) -> list[str]:
    if user.role == 'admin':
        return [
            '可查看和管理全部设备',
            '可创建、编辑、删除并同步 motions',
            '可为设备分配 owner_user_id，为普通用户权限做准备',
        ]
    return [
        '当前账号仅可查看自己名下设备',
        '已为普通用户设备权限预留登录与鉴权骨架',
        '后续接入微信 openid 后可直接按设备归属授权',
    ]
