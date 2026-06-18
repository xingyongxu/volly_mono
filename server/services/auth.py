"""Token 鉴权中间件 + IP 异常检测"""

import time
import secrets
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from core.logger import get_logger

logger = get_logger("auth")

# 不需要设备 token 鉴权的路径
PUBLIC_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/ota"}
PUBLIC_PATH_PREFIXES = ("/v1/app",)

# IP 异常检测：同一 token 短时间内来自多个 IP 则告警
_token_ip_map: dict[str, set[str]] = defaultdict(set)
_token_ip_window: dict[str, float] = {}  # token → window 开始时间
IP_WINDOW_SEC = 300  # 5 分钟窗口
IP_THRESHOLD = 3  # 同一 token 在窗口内超过 3 个不同 IP 则告警


class AuthMiddleware(BaseHTTPMiddleware):
    """Token 鉴权中间件

    检查 Authorization: Bearer <device_token>
    并进行 IP 异常检测
    """

    async def dispatch(self, request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path

        # 公开路径与应用侧接口跳过设备 token 鉴权
        if path in PUBLIC_PATHS or any(path.startswith(prefix) for prefix in PUBLIC_PATH_PREFIXES):
            return await call_next(request)

        # 提取 token
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": "Missing or invalid Authorization header"},
            )

        token = auth_header[7:]  # 去掉 "Bearer "

        # 校验 token 对应的设备
        device_store = request.app.state.device_store
        device_config = device_store.get_device_by_token(token)

        if device_config is None:
            logger.warning(f"Invalid token attempt: {token[:8]}...")
            return JSONResponse(
                status_code=403,
                content={"error": "Invalid device token"},
            )

        # IP 异常检测
        client_ip = request.client.host if request.client else "unknown"
        self._check_ip_anomaly(token, client_ip, device_config.device_id)

        # 将 device_config 注入 request.state 供后续使用
        request.state.device_config = device_config
        request.state.device_id = device_config.device_id

        return await call_next(request)

    @staticmethod
    def _check_ip_anomaly(token: str, client_ip: str, device_id: str):
        """检测同一 token 是否短时间内来自多个 IP"""
        now = time.time()

        # 窗口过期，重置
        window_start = _token_ip_window.get(token, 0)
        if now - window_start > IP_WINDOW_SEC:
            _token_ip_map[token] = set()
            _token_ip_window[token] = now

        _token_ip_map[token].add(client_ip)

        if len(_token_ip_map[token]) > IP_THRESHOLD:
            logger.warning(
                f"IP anomaly detected! device={device_id}, "
                f"token={token[:8]}..., "
                f"ips={_token_ip_map[token]}"
            )


def generate_device_token() -> str:
    """生成新的设备 token"""
    return secrets.token_urlsafe(32)
