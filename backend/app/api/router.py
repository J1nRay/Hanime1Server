"""汇总全部 API 子路由。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.endpoints import (
    auth,
    backup,
    downloads,
    library,
    maintenance,
    media,
    playlists,
    remote,
    schedules,
    settings_api,
    system,
    videos,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["认证"])
api_router.include_router(videos.router, prefix="/videos", tags=["视频"])
api_router.include_router(media.router, prefix="/media", tags=["媒体"])
api_router.include_router(downloads.router, prefix="/downloads", tags=["下载"])
api_router.include_router(library.router, prefix="/library", tags=["资料库"])
api_router.include_router(playlists.router, prefix="/playlists", tags=["播放列表"])
api_router.include_router(settings_api.router, prefix="/settings", tags=["设置"])
api_router.include_router(backup.router, prefix="/backup", tags=["备份"])
api_router.include_router(maintenance.router, prefix="/maintenance", tags=["维护"])
api_router.include_router(schedules.router, prefix="/schedules", tags=["计划任务"])
api_router.include_router(system.router, prefix="/system", tags=["系统"])


api_router.include_router(remote.router, prefix="/remote", tags=["播放器遥控"])
