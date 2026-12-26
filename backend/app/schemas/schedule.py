"""定时计划任务数据模型。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

ScheduleAction = Literal["backup", "health_cleanup", "cache_cleanup"]
ScheduleTrigger = Literal["daily", "interval"]
_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class ScheduledJobCreate(BaseModel):
    name: str = Field(default="", max_length=40)
    action: ScheduleAction = "backup"
    trigger: ScheduleTrigger = "daily"
    time: str = Field(default="03:30", pattern=_TIME_PATTERN)
    interval_minutes: int = Field(default=360, ge=15, le=10080)
    enabled: bool = True
    backup_keep: int = Field(default=7, ge=1, le=30)
    backup_include_settings: bool = True


class ScheduledJobUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=40)
    action: Optional[ScheduleAction] = None
    trigger: Optional[ScheduleTrigger] = None
    time: Optional[str] = Field(default=None, pattern=_TIME_PATTERN)
    interval_minutes: Optional[int] = Field(default=None, ge=15, le=10080)
    enabled: Optional[bool] = None
    backup_keep: Optional[int] = Field(default=None, ge=1, le=30)
    backup_include_settings: Optional[bool] = None


class ScheduledJob(BaseModel):
    id: int
    name: str
    action: ScheduleAction
    trigger: ScheduleTrigger
    time: str = "03:30"
    interval_minutes: int = 360
    enabled: bool = True
    backup_keep: int = 7
    backup_include_settings: bool = True
    next_run_at: str = ""
    last_run_at: str = ""
    last_status: Literal["", "success", "failed"] = ""
    last_message: str = ""
    created_at: str = ""
    updated_at: str = ""


class BackupArchive(BaseModel):
    name: str
    size_bytes: int = 0
    created_at: str = ""


class ScheduleRun(BaseModel):
    """一次计划任务的执行记录（任务被删除后仍保留，名称与动作均为执行时快照）。"""

    id: int
    job_id: int
    job_name: str = ""
    action: str = ""
    source: Literal["manual", "schedule"] = "manual"
    status: Literal["success", "failed"] = "success"
    message: str = ""
    started_at: str = ""
    finished_at: str = ""
    duration_ms: int = 0
    alert_sent: bool = False
    alert_detail: str = ""


class ScheduleRunSummary(BaseModel):
    total: int = 0
    success: int = 0
    failed: int = 0
    last_failure_at: str = ""


class ScheduleRunList(BaseModel):
    items: list[ScheduleRun] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0
    summary: ScheduleRunSummary = Field(default_factory=ScheduleRunSummary)


class ScheduleRunResponse(BaseModel):
    success: bool
    message: str
    job: ScheduledJob
    run: Optional[ScheduleRun] = None
