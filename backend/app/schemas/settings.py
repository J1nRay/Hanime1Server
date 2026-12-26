"""系统设置相关数据模型。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class SpeedScheduleWindow(BaseModel):
    """按时段自动限速的一条规则（本地时间，支持跨午夜）。"""

    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="开始时间 HH:MM")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="结束时间 HH:MM")
    limit_kb: int = Field(ge=0, le=10_000_000, description="该时段限速 KB/s，0 表示不限速")


class SettingsOut(BaseModel):
    app_name: str
    app_version: str
    base_url: str
    fetch_mode: str
    effective_mode: str
    use_proxy: bool
    proxy_url: str
    use_download_proxy: bool
    download_proxy_url: str
    cf_bypass_url: str
    cf_keepalive_enabled: bool
    cf_keepalive_interval: int
    max_concurrent_downloads: int
    download_speed_limit_kb: int
    speed_schedule_enabled: bool = False
    speed_schedule: list[SpeedScheduleWindow] = Field(default_factory=list)
    effective_speed_limit_kb: int = 0
    download_segments: int
    auto_group_by_series: bool
    default_quality: str
    post_download_action: Literal["none", "sleep", "shutdown"] = "none"
    post_download_delay_seconds: int = 60
    webhook_enabled: bool = False
    webhook_url: str = ""
    webhook_format: Literal["generic", "dingtalk", "wecom", "feishu"] = "generic"
    webhook_events: list[Literal["completed", "failed", "all_completed", "schedule_failed"]] = Field(
        default_factory=lambda: ["completed", "failed", "all_completed", "schedule_failed"]
    )
    data_dir: str
    download_dir: str
    default_download_dir: str = ""
    folder_picker_available: bool = False
    db_path: str
    cache_dir: str
    media_allowed_hosts: list[str] = Field(default_factory=list)
    log_level: str = "INFO"
    auth_enabled: bool = False


class SettingsUpdate(BaseModel):
    base_url: Optional[str] = None
    fetch_mode: Optional[Literal["auto", "direct", "bypass"]] = None
    use_proxy: Optional[bool] = None
    proxy_url: Optional[str] = None
    use_download_proxy: Optional[bool] = None
    download_proxy_url: Optional[str] = None
    cf_bypass_url: Optional[str] = None
    cf_keepalive_enabled: Optional[bool] = None
    cf_keepalive_interval: Optional[int] = Field(default=None, ge=60, le=86400)
    max_concurrent_downloads: Optional[int] = Field(default=None, ge=1, le=16)
    download_speed_limit_kb: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    speed_schedule_enabled: Optional[bool] = None
    speed_schedule: Optional[list[SpeedScheduleWindow]] = Field(default=None, max_length=12)
    download_segments: Optional[int] = Field(default=None, ge=1, le=8)
    auto_group_by_series: Optional[bool] = None
    default_quality: Optional[Literal["1080p", "720p", "480p"]] = None
    post_download_action: Optional[Literal["none", "sleep", "shutdown"]] = None
    post_download_delay_seconds: Optional[int] = Field(default=None, ge=0, le=3600)
    webhook_enabled: Optional[bool] = None
    webhook_url: Optional[str] = None
    webhook_format: Optional[Literal["generic", "dingtalk", "wecom", "feishu"]] = None
    webhook_events: Optional[list[Literal["completed", "failed", "all_completed", "schedule_failed"]]] = None
    log_level: Optional[Literal["DEBUG", "INFO", "WARNING", "ERROR"]] = None


class SettingsUpdateResponse(BaseModel):
    success: bool
    message: str
    settings: SettingsOut


class TestProxyRequest(BaseModel):
    proxy_url: Optional[str] = None


class TestWebhookRequest(BaseModel):
    url: Optional[str] = None


class TestResult(BaseModel):
    success: bool
    latency_ms: int = 0
    message: str = ""


class LocalSettingsUpdate(SettingsUpdate):
    # 目录路径不接受备份导入。
    download_dir: Optional[str] = Field(default=None, max_length=1024)
