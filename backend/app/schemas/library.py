"""资料库（收藏 / 稍后观看 / 观看历史）数据模型。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class VideoSnapshot(BaseModel):
    """收藏、稍后观看、历史记录中保存的视频快照。"""

    video_id: str
    title: str = ""
    cover_url: str = ""
    duration: str = ""
    view_count: int = 0
    like_rate: str = ""


class FavoriteItem(VideoSnapshot):
    added_at: str = ""


class WatchLaterItem(VideoSnapshot):
    added_at: str = ""


class WatchLaterQueueItem(WatchLaterItem):
    watch_position: float
    watch_duration: float
    watch_finished: bool


class HistoryItem(VideoSnapshot):
    position: float = 0.0          # 上次播放位置（秒）
    duration_seconds: float = 0.0  # 播放器总时长（秒，精确值）
    finished: bool = False
    watched_at: str = ""


class HistoryUpdate(BaseModel):
    title: Optional[str] = None
    cover_url: Optional[str] = None
    duration_text: Optional[str] = None
    position: float = 0.0
    duration: float = 0.0
    finished: bool = False


class HistoryBatchDeleteRequest(BaseModel):
    video_ids: list[str] = Field(min_length=1, max_length=500)


class HistoryLookupRequest(BaseModel):
    video_ids: list[str] = Field(default_factory=list, max_length=500)


class LibraryStatus(BaseModel):
    favorited: bool = False
    watch_later: bool = False
    history: Optional[HistoryItem] = None
