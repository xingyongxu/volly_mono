from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["admin", "user"]
DeviceScope = Literal["all", "owned"]


class AppUser(BaseModel):
    user_id: str
    tenant_id: str = "tenant_default"
    username: str = Field(..., min_length=1, max_length=64)
    password_hash: str = Field(..., min_length=1)
    role: UserRole = "user"
    display_name: str = Field(..., min_length=1, max_length=64)
    is_active: bool = True
    wechat_openid: str | None = None


class AppUserProfile(BaseModel):
    user_id: str
    username: str
    display_name: str
    role: UserRole
    device_scope: DeviceScope
    wechat_openid_bound: bool = False

    @classmethod
    def from_user(cls, user: AppUser) -> "AppUserProfile":
        return cls(
            user_id=user.user_id,
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            device_scope="all" if user.role == "admin" else "owned",
            wechat_openid_bound=bool(user.wechat_openid),
        )
