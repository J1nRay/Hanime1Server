"""轻量访问保护：单用户访问密码 + 基于 HMAC 的会话 Cookie。

设计目标：
- 仅当配置了 ACCESS_PASSWORD 时启用，默认不启用（本机/内网直接使用）
- 密码只存在服务端配置中，Cookie 中保存其 HMAC 摘要，无法反推密码
- 校验使用常量时间比较，避免时序侧信道
"""

from __future__ import annotations

import hashlib
import hmac
import time

COOKIE_NAME = "h1_session"
SESSION_MAX_AGE = 30 * 24 * 3600  # 30 天

_SESSION_CONTEXT = b"hanime1server-session-v1"
_STREAM_TOKEN_CONTEXT = b"hanime1server-stream-token-v1"

DEFAULT_STREAM_TOKEN_TTL = 6 * 3600    # 默认 6 小时（足够看完一部电影）
MAX_STREAM_TOKEN_TTL = 24 * 3600       # 上限 24 小时
MIN_STREAM_TOKEN_TTL = 60              # 最短 1 分钟

# 未启用访问密码时接口本身即公开，此固定密钥仅用于统一生成签名参数格式，不构成额外暴露面
OPEN_STREAM_SECRET = "hanime1server-open-access-public-stream"


def stream_token_secret(password: str) -> str:
    """启用访问密码时以密码为 HMAC 密钥（修改密码后旧签名自动失效）。"""
    return password if password else OPEN_STREAM_SECRET


def make_stream_signature(secret: str, resource: str, expires_at: int) -> str:
    payload = f"{resource}\n{int(expires_at)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), _STREAM_TOKEN_CONTEXT + payload, hashlib.sha256).hexdigest()


def build_stream_token(
    secret: str, resource: str, ttl_seconds: int = DEFAULT_STREAM_TOKEN_TTL, now: float | None = None
) -> tuple[int, str]:
    """为指定资源签发 (exp, sig)；resource 需精确绑定上游 URL 或本地文件 ID。"""
    ttl = min(MAX_STREAM_TOKEN_TTL, max(MIN_STREAM_TOKEN_TTL, int(ttl_seconds)))
    expires_at = int(time.time() if now is None else now) + ttl
    return expires_at, make_stream_signature(secret, resource, expires_at)


def verify_stream_token(
    secret: str,
    resource: str,
    exp_raw: str | None,
    sig_raw: str | None,
    now: float | None = None,
) -> bool:
    """常量时间校验资源签名与有效期；拒绝过期、格式异常或超出最大有效期的令牌。"""
    if not exp_raw or not sig_raw:
        return False
    try:
        exp = int(exp_raw)
    except (TypeError, ValueError):
        return False
    now_ts = int(time.time() if now is None else now)
    if exp < now_ts or exp > now_ts + MAX_STREAM_TOKEN_TTL:
        return False
    expected = make_stream_signature(secret, resource, exp)
    return hmac.compare_digest(sig_raw, expected)


def session_token(password: str) -> str:
    """由访问密码派生会话令牌（密码修改后旧 Cookie 自动失效）。"""
    return hmac.new(password.encode("utf-8"), _SESSION_CONTEXT, hashlib.sha256).hexdigest()


def verify_password(password: str, expected: str) -> bool:
    if not expected:
        return True
    return hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))


def is_valid_session(token: str | None, password: str) -> bool:
    """未启用密码时恒为 True；启用后校验 Cookie 是否为当前密码派生的令牌。"""
    if not password:
        return True
    if not token:
        return False
    return hmac.compare_digest(token, session_token(password))
