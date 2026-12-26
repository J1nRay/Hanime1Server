"""播放列表（自定义合集）接口。"""

from __future__ import annotations

import re

from fastapi import APIRouter

from app.container import playlist_service
from app.core.errors import BadRequestError
from app.schemas.playlist import (
    PlaylistCreate,
    PlaylistDetail,
    PlaylistItemAdd,
    PlaylistReorder,
    PlaylistSummary,
    PlaylistUpdate,
)

router = APIRouter()
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


@router.get("", response_model=list[PlaylistSummary], summary="播放列表（合集）列表")
async def list_playlists() -> list[PlaylistSummary]:
    return [PlaylistSummary(**item) for item in await playlist_service.list_summaries()]


@router.post("", response_model=PlaylistDetail, summary="新建播放列表")
async def create_playlist(payload: PlaylistCreate) -> PlaylistDetail:
    return PlaylistDetail(**await playlist_service.create(payload.name, payload.description))


@router.get("/{playlist_id}", response_model=PlaylistDetail, summary="播放列表详情")
async def get_playlist(playlist_id: int) -> PlaylistDetail:
    return PlaylistDetail(**await playlist_service.get_detail(playlist_id))


@router.put("/{playlist_id}", response_model=PlaylistDetail, summary="修改名称/简介")
async def update_playlist(playlist_id: int, payload: PlaylistUpdate) -> PlaylistDetail:
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    return PlaylistDetail(
        **await playlist_service.update(playlist_id, name=updates.get("name"), description=updates.get("description"))
    )


@router.delete("/{playlist_id}", summary="删除播放列表")
async def delete_playlist(playlist_id: int) -> dict:
    removed = await playlist_service.delete(playlist_id)
    return {"success": True, "removed": removed}


@router.post("/{playlist_id}/items", response_model=PlaylistDetail, summary="加入播放列表")
async def add_playlist_item(playlist_id: int, payload: PlaylistItemAdd) -> PlaylistDetail:
    if not _VIDEO_ID_RE.match(payload.video_id.strip()):
        raise BadRequestError("无效的视频 ID")
    return PlaylistDetail(**await playlist_service.add_item(playlist_id, payload.model_dump()))


@router.delete("/{playlist_id}/items/{video_id}", response_model=PlaylistDetail, summary="移出播放列表")
async def remove_playlist_item(playlist_id: int, video_id: str) -> PlaylistDetail:
    return PlaylistDetail(**await playlist_service.remove_item(playlist_id, video_id))


@router.put("/{playlist_id}/order", response_model=PlaylistDetail, summary="调整播放列表顺序")
async def reorder_playlist(playlist_id: int, payload: PlaylistReorder) -> PlaylistDetail:
    return PlaylistDetail(**await playlist_service.reorder(playlist_id, payload.video_ids))
