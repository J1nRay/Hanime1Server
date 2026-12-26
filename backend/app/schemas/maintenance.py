"""数据体检与清理相关数据模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.timeutil import now_iso

MaintenanceAction = Literal[
    "missing_download_records",
    "temp_files",
    "orphan_files",
    "unused_image_cache",
    "orphan_playlist_items",
    "broken_records",
]


class MaintenanceSample(BaseModel):
    """体检结果中的示例条目（最多展示前若干条）。"""

    name: str
    detail: str = ""
    size_bytes: int = 0


class MaintenanceSamples(BaseModel):
    missing_downloads: list[MaintenanceSample] = Field(default_factory=list)
    temp_files: list[MaintenanceSample] = Field(default_factory=list)
    orphan_files: list[MaintenanceSample] = Field(default_factory=list)
    unused_images: list[MaintenanceSample] = Field(default_factory=list)
    broken_records: list[MaintenanceSample] = Field(default_factory=list)


class MaintenanceCounts(BaseModel):
    downloads_total: int = 0
    downloads_completed: int = 0
    missing_download_records: int = 0
    temp_files: int = 0
    temp_bytes: int = 0
    orphan_files: int = 0
    orphan_bytes: int = 0
    orphan_playlist_items: int = 0
    broken_records: int = 0
    unused_image_cache: int = 0
    unused_image_bytes: int = 0
    image_cache_files: int = 0
    image_cache_bytes: int = 0
    download_files: int = 0
    download_dir_bytes: int = 0
    db_size_bytes: int = 0


class MaintenanceReport(BaseModel):
    checked_at: str = Field(default_factory=now_iso)
    healthy: bool = True
    issue_count: int = 0            # 需要处理的问题总数（不含未引用缓存）
    reclaimable_bytes: int = 0      # 清理可释放的磁盘空间
    last_cleanup_at: str = ""
    counts: MaintenanceCounts = Field(default_factory=MaintenanceCounts)
    samples: MaintenanceSamples = Field(default_factory=MaintenanceSamples)


class MaintenanceCleanupRequest(BaseModel):
    actions: list[MaintenanceAction] = Field(min_length=1, max_length=6)


class MaintenanceRemoved(BaseModel):
    missing_download_records: int = 0
    temp_files: int = 0
    orphan_files: int = 0
    unused_image_cache: int = 0
    orphan_playlist_items: int = 0
    broken_records: int = 0


class MaintenanceCleanupResult(BaseModel):
    success: bool = True
    message: str = ""
    removed: MaintenanceRemoved = Field(default_factory=MaintenanceRemoved)
    freed_bytes: int = 0
    report: MaintenanceReport = Field(default_factory=MaintenanceReport)
