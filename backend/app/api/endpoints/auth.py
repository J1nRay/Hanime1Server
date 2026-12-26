"""访问保护相关接口：状态查询、登录、退出。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.container import settings
from app.core.auth import (
    COOKIE_NAME,
    SESSION_MAX_AGE,
    is_valid_session,
    session_token,
    verify_password,
)

router = APIRouter()


class AuthStatus(BaseModel):
    enabled: bool
    authenticated: bool


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def _status(request: Request) -> AuthStatus:
    password = settings.access_password
    enabled = bool(password)
    return AuthStatus(
        enabled=enabled,
        authenticated=(not enabled) or is_valid_session(request.cookies.get(COOKIE_NAME), password),
    )


@router.get("/status", response_model=AuthStatus, summary="访问保护状态")
async def auth_status(request: Request) -> AuthStatus:
    return _status(request)


@router.post("/login", response_model=AuthStatus, summary="使用访问密码登录")
async def auth_login(payload: LoginRequest, response: Response) -> AuthStatus:
    password = settings.access_password
    if not password:
        return AuthStatus(enabled=False, authenticated=True)
    if not verify_password(payload.password, password):
        await asyncio.sleep(0.4)  # 轻微延时，降低暴力尝试速度
        raise HTTPException(status_code=401, detail="访问密码不正确")
    response.set_cookie(
        COOKIE_NAME,
        session_token(password),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return AuthStatus(enabled=True, authenticated=True)


@router.post("/logout", response_model=AuthStatus, summary="退出登录")
async def auth_logout(response: Response) -> AuthStatus:
    response.delete_cookie(COOKIE_NAME, path="/")
    enabled = bool(settings.access_password)
    return AuthStatus(enabled=enabled, authenticated=not enabled)
