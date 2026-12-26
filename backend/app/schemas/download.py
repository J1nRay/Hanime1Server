"""下载任务数据模型。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

DownloadStatus = Literal["queued", "downloading", "paused", "completed", "failed"]
DownloadAction = Literal["pause", "resume", "retry", "delete", "priority_up", "priority_down"]


class SegmentModel(BaseModel):
    start: int
    end: int
    downloaded: int = 0


class DownloadRecord(BaseModel):
    video_id: str
    title: str = ""
    cover_url: str = ""
    series_title: str = ""
    quality: str = ""
    download_root: str = Field(default="", exclude=True)
    filename: str = ""          # 相对下载目录的路径
    url: str = ""               # 上游视频地址
    status: DownloadStatus = "queued"
    total_size: int = 0
    downloaded: int = 0
    speed: float = 0.0          # bytes/s
    error: str = ""
    retries: int = 0
    priority: int = 0           # -1 低 / 0 普通 / 1 高；仅影响排队与暂停任务的调度顺序
    queue_order: int = 0        # 同优先级内的手动队列顺序（越小越先调度）
    segments: list[SegmentModel] = Field(default_factory=list)
    created_at: str = ""
    completed_at: str = ""
    updated_at: str = ""


class DownloadStartRequest(BaseModel):
    video_id: str
    quality: Optional[str] = None
    force: bool = False


class DownloadActionRequest(BaseModel):
    video_id: str
    action: DownloadAction


class DownloadActionResponse(BaseModel):
    success: bool
    message: str
    record: Optional[DownloadRecord] = None


class DownloadBatchRequest(BaseModel):
    action: Literal["pause_all", "resume_all", "clear_completed"]


class DownloadBatchResponse(BaseModel):
    success: bool = True
    action: str
    affected: int = 0
    message: str = ""


class DownloadStartBatchRequest(BaseModel):
    video_ids: list[str] = Field(min_length=1, max_length=100)
    quality: Optional[str] = None


class DownloadReorderRequest(BaseModel):
    video_ids: list[str] = Field(min_length=1, max_length=500)


class DownloadReorderResponse(BaseModel):
    success: bool
    message: str
    records: list[DownloadRecord] = Field(default_factory=list)


class PowerStatus(BaseModel):
    """全部下载完成后的收尾动作状态。"""

    action: str = "none"
    delay_seconds: int = 60
    pending: bool = False
    pending_action: Optional[str] = None
    deadline: Optional[str] = None
    remaining_seconds: int = 0
    supported_actions: list[str] = Field(default_factory=lambda: ["none", "sleep", "shutdown"])


class PowerCancelResponse(BaseModel):
    success: bool
    message: str
