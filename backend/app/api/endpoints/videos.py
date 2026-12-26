"""视频相关接口。"""

from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Query

from app.container import video_service
from app.core.errors import NotFoundError
from app.schemas.video import (
    CommentReply,
    HomeData,
    SearchOptions,
    SearchResult,
    VideoComment,
    VideoDetail,
)

router = APIRouter()

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


@router.get("/home", response_model=HomeData, summary="首页聚合数据")
async def get_home() -> HomeData:
    return await video_service.get_home()


@router.get("/search/options", response_model=SearchOptions, summary="搜索筛选项")
async def get_search_options() -> SearchOptions:
    return await video_service.get_search_options()


@router.get("/search", response_model=SearchResult, summary="搜索视频")
async def search_videos(
    query: Optional[str] = Query(None, max_length=100, description="关键词"),
    genre: Optional[str] = Query(None, max_length=60, description="影片类型"),
    tags: Optional[list[str]] = Query(None, description="标签（可重复传参）"),
    form_tags: Optional[list[str]] = Query(None, alias="tags[]"),
    duration: Optional[str] = Query(None, max_length=40, description="影片时长"),
    date: Optional[str] = Query(None, max_length=40, description="发布日期"),
    search_type: Optional[str] = Query(None, alias="type", max_length=60),
    broad: bool = Query(False, description="宽泛匹配"),
    sort: Optional[str] = Query(None, max_length=60, description="排序方式"),
    year: Optional[int] = Query(None, ge=1970, le=2100, description="年份"),
    month: Optional[int] = Query(None, ge=1, le=12, description="月份"),
    page: int = Query(1, ge=1, le=1000, description="页码"),
) -> SearchResult:
    cleaned_tags = [tag.strip() for tag in (tags or []) + (form_tags or []) if tag and tag.strip()]
    return await video_service.search(
        query=(query or "").strip() or None,
        genre=(genre or "").strip() or None,
        tags=list(dict.fromkeys(cleaned_tags)) or None,
        duration=(duration or "").strip(),
        date=(date or "").strip(),
        search_type=(search_type or "").strip(),
        broad=broad,
        sort=(sort or "").strip() or None,
        year=year,
        month=month,
        page=page,
    )


@router.get("/comments/{comment_id}/replies", response_model=list[CommentReply], summary="评论回复")
async def get_comment_replies(comment_id: str) -> list[CommentReply]:
    if not _VIDEO_ID_RE.match(comment_id):
        raise NotFoundError("无效的评论 ID")
    return await video_service.get_replies(comment_id)


@router.get("/{video_id}/comments", response_model=list[VideoComment], summary="视频评论")
async def get_video_comments(video_id: str) -> list[VideoComment]:
    if not _VIDEO_ID_RE.match(video_id):
        raise NotFoundError("无效的视频 ID")
    return await video_service.get_comments(video_id)


@router.get("/{video_id}", response_model=VideoDetail, summary="视频详情")
async def get_video_detail(video_id: str) -> VideoDetail:
    if not _VIDEO_ID_RE.match(video_id):
        raise NotFoundError("无效的视频 ID")
    return await video_service.get_detail(video_id)
