"""资料库接口：收藏、稍后观看、观看历史。"""

from __future__ import annotations

from fastapi import APIRouter, Body
from pydantic import BaseModel

from app.container import library_service
from app.schemas.library import (
    FavoriteItem,
    HistoryBatchDeleteRequest,
    HistoryItem,
    HistoryLookupRequest,
    HistoryUpdate,
    LibraryStatus,
    WatchLaterItem,
    WatchLaterQueueItem,
)

router = APIRouter()


class SnapshotBody(BaseModel):
    """收藏 / 稍后观看时前端提交的视频快照（video_id 由路径参数提供）。"""

    title: str = ""
    cover_url: str = ""
    duration: str = ""
    view_count: int = 0
    like_rate: str = ""


# ------------------------------------------------------------------ 收藏
@router.get("/favorites", response_model=list[FavoriteItem], summary="收藏列表")
async def list_favorites() -> list[FavoriteItem]:
    return [FavoriteItem(**item) for item in await library_service.list_favorites()]


@router.put("/favorites/{video_id}", response_model=FavoriteItem, summary="加入收藏")
async def add_favorite(video_id: str, payload: SnapshotBody = Body(default=SnapshotBody())) -> FavoriteItem:
    item = await library_service.add_favorite({**payload.model_dump(), "video_id": video_id})
    return FavoriteItem(**item)


@router.delete("/favorites/{video_id}", summary="取消收藏")
async def remove_favorite(video_id: str) -> dict:
    removed = await library_service.remove_favorite(video_id)
    return {"success": True, "removed": removed}


# ------------------------------------------------------------------ 稍后观看
@router.get("/watch-later", response_model=list[WatchLaterQueueItem], summary="稍后观看列表")
async def list_watch_later() -> list[WatchLaterQueueItem]:
    return [WatchLaterQueueItem(**item) for item in await library_service.list_watch_later()]


@router.put("/watch-later/{video_id}", response_model=WatchLaterItem, summary="加入稍后观看")
async def add_watch_later(video_id: str, payload: SnapshotBody = Body(default=SnapshotBody())) -> WatchLaterItem:
    item = await library_service.add_watch_later({**payload.model_dump(), "video_id": video_id})
    return WatchLaterItem(**item)


@router.delete("/watch-later/{video_id}", summary="移出稍后观看")
async def remove_watch_later(video_id: str) -> dict:
    removed = await library_service.remove_watch_later(video_id)
    return {"success": True, "removed": removed}


# ------------------------------------------------------------------ 观看历史
@router.get("/history", response_model=list[HistoryItem], summary="观看历史")
async def list_history() -> list[HistoryItem]:
    return [HistoryItem(**item) for item in await library_service.list_history()]


@router.post("/history/lookup", response_model=list[HistoryItem], summary="批量查询观看进度")
async def lookup_history(payload: HistoryLookupRequest) -> list[HistoryItem]:
    return [HistoryItem(**item) for item in await library_service.get_history_many(payload.video_ids)]


@router.put("/history/{video_id}", response_model=HistoryItem, summary="记录观看进度")
async def record_history(video_id: str, payload: HistoryUpdate) -> HistoryItem:
    item = await library_service.record_progress(video_id, payload)
    return HistoryItem(**item)


@router.delete("/history/{video_id}", summary="删除单条历史")
async def remove_history(video_id: str) -> dict:
    removed = await library_service.remove_history(video_id)
    return {"success": True, "removed": removed}


@router.post("/history/batch-delete", summary="批量删除观看历史")
async def remove_history_many(payload: HistoryBatchDeleteRequest) -> dict:
    removed = await library_service.remove_history_many(payload.video_ids)
    return {"success": True, "removed": removed}


@router.delete("/history", summary="清空全部历史")
async def clear_history() -> dict:
    removed = await library_service.clear_history()
    return {"success": True, "removed": removed}


# ------------------------------------------------------------------ 聚合状态
@router.get("/status/{video_id}", response_model=LibraryStatus, summary="视频的资料库状态")
async def get_status(video_id: str) -> LibraryStatus:
    return LibraryStatus(**await library_service.status(video_id))
