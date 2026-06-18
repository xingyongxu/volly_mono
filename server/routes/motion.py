"""舵机动作编排资源 API"""

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from config import DEFAULT_TENANT_ID
from core.logger import get_logger
from routes.device_session import _execute_mcp_tool_call

logger = get_logger("motion")
router = APIRouter()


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


def _resolve_tenant_id(request: Request) -> str:
    device_config = getattr(request.state, "device_config", None)
    return getattr(device_config, "tenant_id", DEFAULT_TENANT_ID)


def _serialize_motion(motion_store, motion: dict) -> dict:
    tenant_id = motion["tenant_id"]
    return {
        **motion,
        "bound_device_ids": motion_store.get_bound_devices(motion["id"], tenant_id),
    }


def _get_motion_or_404(motion_store, motion_id: int):
    motion = motion_store.get_motion(motion_id)
    if motion is None:
        return None, JSONResponse(status_code=404, content={"error": "Motion not found"})
    return motion, None


@router.get("/motions")
async def list_motions(request: Request):
    motion_store = request.app.state.motion_store
    motions = motion_store.list_motions(_resolve_tenant_id(request))
    return {
        "motions": [_serialize_motion(motion_store, motion) for motion in motions],
        "total": len(motions),
    }


@router.post("/motions")
async def create_motion(req: MotionCreateRequest, request: Request):
    motion_store = request.app.state.motion_store
    tenant_id = _resolve_tenant_id(request)
    try:
        motion = motion_store.create_motion(
            name=req.name.strip(),
            description=req.description.strip(),
            keyframes=req.keyframes,
            tenant_id=tenant_id,
        )
    except sqlite3.IntegrityError:
        return JSONResponse(status_code=409, content={"error": "Motion name already exists"})
    return _serialize_motion(motion_store, motion)


@router.get("/motions/{motion_id}")
async def get_motion(motion_id: int, request: Request):
    motion_store = request.app.state.motion_store
    motion, error = _get_motion_or_404(motion_store, motion_id)
    if error:
        return error
    if motion["tenant_id"] != _resolve_tenant_id(request):
        return JSONResponse(status_code=404, content={"error": "Motion not found"})
    return _serialize_motion(motion_store, motion)


@router.patch("/motions/{motion_id}")
async def update_motion(motion_id: int, req: MotionUpdateRequest, request: Request):
    motion_store = request.app.state.motion_store
    tenant_id = _resolve_tenant_id(request)
    motion = motion_store.get_motion(motion_id, tenant_id)
    error = None if motion else JSONResponse(status_code=404, content={"error": "Motion not found"})
    if error:
        return error

    updates = req.model_dump(exclude_none=True)
    if "name" in updates:
        updates["name"] = updates["name"].strip()
    if "description" in updates:
        updates["description"] = updates["description"].strip()
    try:
        updated = motion_store.update_motion(motion["id"], tenant_id=tenant_id, **updates)
    except sqlite3.IntegrityError:
        return JSONResponse(status_code=409, content={"error": "Motion name already exists"})
    return _serialize_motion(motion_store, updated)


@router.delete("/motions/{motion_id}")
async def delete_motion(motion_id: int, request: Request):
    motion_store = request.app.state.motion_store
    tenant_id = _resolve_tenant_id(request)
    motion = motion_store.get_motion(motion_id, tenant_id)
    error = None if motion else JSONResponse(status_code=404, content={"error": "Motion not found"})
    if error:
        return error
    motion_store.delete_motion(motion["id"], tenant_id)
    return {"deleted": True, "motion_id": motion_id}


@router.post("/motions/{motion_id}/bindings")
async def bind_motion(motion_id: int, req: MotionBindRequest, request: Request):
    motion_store = request.app.state.motion_store
    device_store = request.app.state.device_store
    tenant_id = _resolve_tenant_id(request)
    motion = motion_store.get_motion(motion_id, tenant_id)
    error = None if motion else JSONResponse(status_code=404, content={"error": "Motion not found"})
    if error:
        return error

    device_ids = sorted({device_id.strip() for device_id in req.device_ids if device_id.strip()})
    invalid_device_ids = [
        device_id for device_id in device_ids if device_store.get_device(device_id) is None
    ]
    if invalid_device_ids:
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid device ids", "device_ids": invalid_device_ids},
        )

    added = motion_store.bind_motion_to_devices(motion["id"], device_ids, tenant_id)
    return {
        "motion_id": motion_id,
        "added_bindings": added,
        "bound_device_ids": motion_store.get_bound_devices(motion["id"], tenant_id),
    }


@router.delete("/motions/{motion_id}/bindings/{device_id}")
async def unbind_motion(motion_id: int, device_id: str, request: Request):
    motion_store = request.app.state.motion_store
    tenant_id = _resolve_tenant_id(request)
    motion = motion_store.get_motion(motion_id, tenant_id)
    error = None if motion else JSONResponse(status_code=404, content={"error": "Motion not found"})
    if error:
        return error

    removed = motion_store.unbind_motion_from_device(motion["id"], device_id, tenant_id)
    if not removed:
        return JSONResponse(status_code=404, content={"error": "Binding not found"})
    return {
        "motion_id": motion_id,
        "device_id": device_id,
        "removed": True,
    }


@router.post("/motions/{motion_id}/sync")
async def sync_motion(motion_id: int, req: MotionSyncRequest, request: Request):
    motion_store = request.app.state.motion_store
    connected_device_sessions = request.app.state.connected_device_sessions
    tenant_id = _resolve_tenant_id(request)
    motion = motion_store.get_motion(motion_id, tenant_id)
    error = None if motion else JSONResponse(status_code=404, content={"error": "Motion not found"})
    if error:
        return error

    target_device_ids = req.device_ids or motion_store.get_bound_devices(motion["id"], tenant_id)
    if not target_device_ids:
        return JSONResponse(
            status_code=400,
            content={"error": "No bound devices for this motion"},
        )

    results = []
    for device_id in target_device_ids:
        connection = connected_device_sessions.get(device_id)
        if not connection:
            results.append({
                "device_id": device_id,
                "status": "offline",
            })
            continue

        result = await _execute_mcp_tool_call(
            connection["websocket"],
            connection["session"],
            "servo.register_motion",
            {
                "name": motion["name"],
                "keyframes": motion["keyframes"],
            },
        )
        results.append({
            "device_id": device_id,
            "status": "failed" if result.get("error") else "synced",
            "result": result,
        })

    return {
        "motion_id": motion_id,
        "motion_name": motion["name"],
        "results": results,
    }
