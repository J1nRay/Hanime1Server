"""业务异常类型。API 层统一转换为 JSON 错误响应。"""

from __future__ import annotations


class AppError(Exception):
    """携带 HTTP 状态码的业务异常。"""

    status_code: int = 500

    def __init__(self, detail: str, *, status_code: int | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code


class BadRequestError(AppError):
    status_code = 400


class NotFoundError(AppError):
    status_code = 404


class UpstreamError(AppError):
    """上游站点不可达、返回异常或页面结构无法解析。"""

    status_code = 502


class CloudflareChallengeError(UpstreamError):
    """上游返回了 Cloudflare 验证页，且当前直连方式无法突破。"""


class DownloadPaused(Exception):
    """内部控制流：下载任务被用户暂停。"""


class DownloadCancelled(Exception):
    """内部控制流：下载任务被取消/删除。"""
