"""播放列表（自定义合集）数据模型。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.library import VideoSnapshot

MAX_PLAYLIST_ITEMS = 500


class PlaylistItem(VideoSnapshot):
    position: int = 0
    added_at: str = ""
    watch_position: float = 0.0      # 观看历史中的当前进度（秒），无记录为 0
    watch_duration: float = 0.0      # 播放器上报的精确总时长（秒）
    watch_finished: bool = False     # 是否已看完


class PlaylistSummary(BaseModel):
    id: int
    name: str
    description: str = ""
    item_count: int = 0
    covers: list[str] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""


class PlaylistDetail(PlaylistSummary):
    items: list[PlaylistItem] = Field(default_factory=list)


class PlaylistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)


class PlaylistUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    description: Optional[str] = Field(default=None, max_length=200)


class PlaylistItemAdd(BaseModel):
    video_id: str = Field(min_length=1, max_length=32)
    title: str = ""
    cover_url: str = ""
    duration: str = ""
    view_count: int = 0
    like_rate: str = ""


class PlaylistReorder(BaseModel):
    video_ids: list[str] = Field(max_length=MAX_PLAYLIST_ITEMS)
