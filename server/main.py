"""FastAPI 启动入口"""

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import HOST, PORT, VERSION, DEBUG
from core.logger import setup_logger
from routes import v1_router, health_router, device_session_router
from services.auth import AuthMiddleware
from services.app_auth import AppAuthService
from services.db_migrations import run_migrations
from services.device_store import DeviceStore
from services.memory import MemoryManager
from services.motion_store import MotionStore

logger = setup_logger()

# 全局启动时间，用于 /health 上报 uptime
START_TIME = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时加载设备配置和记忆管理器"""
    logger.info(f"Cloud Brain v{VERSION} starting...")

    run_migrations()

    # 初始化全局单例
    app.state.start_time = START_TIME
    app.state.device_store = DeviceStore()
    app.state.memory = MemoryManager()
    app.state.motion_store = MotionStore()
    app.state.app_auth_service = AppAuthService()
    app.state.connected_device_sessions = {}

    logger.info(
        f"Loaded {app.state.device_store.active_count} devices, "
        f"memory DB ready, motion DB ready, app auth ready"
    )
    yield
    logger.info("Cloud Brain shutting down...")


app = FastAPI(
    title="会说话的硬件 — 云端大脑",
    version=VERSION,
    lifespan=lifespan,
)

# CORS — 允许小程序等前端调用 (V2+)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Token 鉴权中间件
app.add_middleware(AuthMiddleware)

# 注册路由
app.include_router(health_router)
app.include_router(device_session_router)
app.include_router(v1_router, prefix="/v1")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=DEBUG)
