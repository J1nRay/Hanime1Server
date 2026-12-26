"""备份与迁移数据模型。"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.playlist import MAX_PLAYLIST_ITEMS

BACKUP_APP = "Hanime1Server"
BACKUP_VERSION = 1


class BackupItem(BaseModel):
    """收藏 / 稍后观看条目（宽松校验，无效条目在导入时跳过并计数）。"""

    model_config = ConfigDict(extra="ignore")

    video_id: str = ""
    title: str = ""
    cover_url: str = ""
    duration: str = ""
    view_count: int = 0
    like_rate: str = ""
    added_at: str = ""


class BackupHistoryItem(BackupItem):
    position: float = 0.0
    duration_seconds: float = 0.0
    finished: bool = False
    watched_at: str = ""


class BackupPlaylistItem(BackupItem):
    pass


class BackupPlaylist(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = ""
    description: str = ""
    created_at: str = ""
    updated_at: str = ""
    items: list[BackupPlaylistItem] = Field(default_factory=list, max_length=MAX_PLAYLIST_ITEMS)


class BackupData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    favorites: list[BackupItem] = Field(default_factory=list, max_length=5000)
    watch_later: list[BackupItem] = Field(default_factory=list, max_length=5000)
    history: list[BackupHistoryItem] = Field(default_factory=list, max_length=5000)
    playlists: list[BackupPlaylist] = Field(default_factory=list, max_length=300)
    settings: Optional[dict[str, Any]] = None


class BackupFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    app: str = BACKUP_APP
    version: int = BACKUP_VERSION
    exported_at: str = ""
    counts: dict[str, int] = Field(default_factory=dict)
    data: BackupData


class BackupImportRequest(BaseModel):
    mode: Literal["merge", "replace"] = "merge"
    import_settings: bool = False
    backup: BackupFile


class BackupCounts(BaseModel):
    favorites: int = 0
    watch_later: int = 0
    history: int = 0
    playlists: int = 0
    playlist_items: int = 0

    @property
    def total(self) -> int:
        return self.favorites + self.watch_later + self.history + self.playlists + self.playlist_items


class BackupImportResult(BaseModel):
    success: bool = True
    mode: str = "merge"
    message: str = ""
    imported: BackupCounts = Field(default_factory=BackupCounts)
    skipped: BackupCounts = Field(default_factory=BackupCounts)
    settings_applied: bool = False


class BackupInfo(BaseModel):
    version: int = BACKUP_VERSION
    counts: BackupCounts = Field(default_factory=BackupCounts)
    last_export_at: str = ""
    last_import_at: str = ""
    db_size_bytes: int = 0
    db_path: str = ""
