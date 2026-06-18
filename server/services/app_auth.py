from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time

from fastapi import Depends, HTTPException, Request

from config import APP_SESSION_TTL_SEC, DB_PATH, DEFAULT_TENANT_ID
from core.logger import get_logger
from models.app_user import AppUser

logger = get_logger("app_auth")


def hash_password(password: str) -> str:
    salted = f"volly::{password}".encode("utf-8")
    return hashlib.sha256(salted).hexdigest()


class AppAuthService:
    def __init__(self, db_path: str | None = None, session_ttl_sec: int | None = None):
        path = db_path or DB_PATH
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.session_ttl_sec = session_ttl_sec or APP_SESSION_TTL_SEC
        self.sessions: dict[str, dict] = {}
        logger.info(f"AppAuthService initialized: {path}")

    def _row_to_user(self, row: sqlite3.Row | None) -> AppUser | None:
        if row is None:
            return None
        payload = {
            "user_id": row["user_id"],
            "tenant_id": row["tenant_id"],
            "username": row["username"],
            "password_hash": row["password_hash"],
            "role": row["role"],
            "display_name": row["display_name"],
            "is_active": bool(row["is_active"]),
            "wechat_openid": row["wechat_openid"] if "wechat_openid" in row.keys() else None,
        }
        return AppUser.model_validate(payload)

    def list_users(self, tenant_id: str | None = None) -> list[AppUser]:
        sql = "SELECT * FROM app_users WHERE is_active = 1"
        params: list[object] = []
        if tenant_id:
            sql += " AND tenant_id = ?"
            params.append(tenant_id)
        sql += " ORDER BY role = 'user', username"
        rows = self.conn.execute(sql, params).fetchall()
        return [user for row in rows if (user := self._row_to_user(row)) is not None]

    def get_user_by_id(self, user_id: str) -> AppUser | None:
        row = self.conn.execute(
            "SELECT * FROM app_users WHERE user_id = ? AND is_active = 1",
            (user_id,),
        ).fetchone()
        return self._row_to_user(row)

    def authenticate(
        self,
        username: str,
        password: str,
        tenant_id: str | None = None,
    ) -> tuple[AppUser, str] | None:
        tenant = tenant_id or DEFAULT_TENANT_ID
        row = self.conn.execute(
            """
            SELECT * FROM app_users
            WHERE username = ? AND tenant_id = ? AND is_active = 1
            """,
            (username.strip(), tenant),
        ).fetchone()
        user = self._row_to_user(row)
        if user is None:
            return None
        if user.password_hash != hash_password(password):
            return None

        token = secrets.token_urlsafe(32)
        self.sessions[token] = {
            "user_id": user.user_id,
            "tenant_id": user.tenant_id,
            "expires_at": time.time() + self.session_ttl_sec,
        }
        logger.info(f"App login success user={user.username} role={user.role}")
        return user, token

    def get_user_by_token(self, token: str) -> AppUser | None:
        self._cleanup_sessions()
        session = self.sessions.get(token)
        if not session:
            return None
        return self.get_user_by_id(str(session.get("user_id", "")))

    def logout(self, token: str) -> None:
        self.sessions.pop(token, None)

    def _cleanup_sessions(self) -> None:
        now = time.time()
        expired_tokens = [token for token, session in self.sessions.items() if float(session.get("expires_at", 0)) <= now]
        for token in expired_tokens:
            self.sessions.pop(token, None)


def extract_bearer_token(request: Request) -> str:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    return auth_header[7:]


async def get_current_app_user(request: Request) -> AppUser:
    token = extract_bearer_token(request)
    auth_service: AppAuthService | None = getattr(request.app.state, "app_auth_service", None)
    if auth_service is None:
        raise HTTPException(status_code=500, detail="App auth service not initialized")

    user = auth_service.get_user_by_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="App session expired or invalid")

    request.state.app_user = user
    request.state.app_access_token = token
    return user


async def require_admin_user(user: AppUser = Depends(get_current_app_user)) -> AppUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin permission required")
    return user
