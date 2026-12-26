"""外部播放器调用相关数据模型。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.core.auth import DEFAULT_STREAM_TOKEN_TTL, MAX_STREAM_TOKEN_TTL, MIN_STREAM_TOKEN_TTL


class ExternalPlayRequest(BaseModel):
    video_id: str = Field(min_length=1, max_length=32)
    source: Literal["online", "local"] = "online"
    quality: Optional[str] = Field(default=None, max_length=20)
    ttl_seconds: int = Field(
        default=DEFAULT_STREAM_TOKEN_TTL,
        ge=MIN_STREAM_TOKEN_TTL,
        le=MAX_STREAM_TOKEN_TTL,
        description="签名播放地址有效期（秒），默认 6 小时，最长 24 小时",
    )


class ExternalPlayOut(BaseModel):
    video_id: str
    source: Literal["online", "local"]
    quality: str
    stream_path: str = Field(description="带签名参数的相对播放地址（以 /api/ 开头），前端拼接访问源站后使用")
    expires_at: int = Field(description="签名过期时间（Unix 秒）")
    ttl_seconds: int
    auth_protected: bool = Field(description="服务是否启用了访问密码（用于前端提示免登录签名已生效）")
