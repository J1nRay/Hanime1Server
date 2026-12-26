"""系统状态接口：健康检查、运行统计（含存储占用）。"""

from __future__ import annotations

import asyncio
import os
import shutil
import time
from pathlib import Path

from fastapi import APIRouter

from app.container import download_manager, fetcher, media_service, settings, video_service

router = APIRouter()
_STARTED_AT = time.monotonic()


def _compute_storage(download_dir: Path) -> dict:
    """统计下载目录占用与所在磁盘剩余空间（在线程中执行，避免阻塞事件循环）。"""
    total_size = 0
    file_count = 0
    if download_dir.exists():
        for root, _dirs, files in os.walk(download_dir):
            for name in files:
                try:
                    total_size += os.path.getsize(os.path.join(root, name))
                    file_count += 1
                except OSError:
                    continue
    usage = None
    probe = download_dir if download_dir.exists() else download_dir.parent
    try:
        usage = shutil.disk_usage(str(probe))
    except OSError:
        usage = None
    return {
        "downloads_size_bytes": total_size,
        "downloads_file_count": file_count,
        "disk_total_bytes": usage.total if usage else 0,
        "disk_free_bytes": usage.free if usage else 0,
        "disk_used_percent": round((usage.used / usage.total) * 100, 1) if usage and usage.total else 0.0,
    }


@router.get("/health", summary="健康检查")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "mode": fetcher.fetch_mode,
        "auth_enabled": bool(settings.access_password),
        "uptime_seconds": int(time.monotonic() - _STARTED_AT),
    }


@router.get("/stats", summary="运行统计")
async def stats() -> dict:
    storage = await asyncio.to_thread(_compute_storage, settings.download_dir)
    return {
        "mode": fetcher.fetch_mode,
        "uptime_seconds": int(time.monotonic() - _STARTED_AT),
        "downloads": download_manager.counts(),
        "speed_limit": download_manager.speed_limit_status(),
        "image_cache": media_service.image_cache_info(),
        "video_cache": video_service.cache_stats(),
        "storage": storage,
    }
