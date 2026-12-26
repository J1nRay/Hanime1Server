"""视频服务：缓存 + 结构转换 + 播放地址生成。"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Optional
from urllib.parse import quote

from app.config import Settings
from app.core.cache import AsyncTTLCache
from app.core.errors import UpstreamError
from app.core.textutil import to_simplified
from app.schemas.video import (
    Banner,
    CommentReply,
    HomeData,
    HomeSection,
    OptionItem,
    SearchOptions,
    SearchResult,
    TagGroup,
    VideoComment,
    VideoDetail,
    VideoItem,
    VideoStream,
)
from app.scraper.client import HanimeClient

logger = logging.getLogger(__name__)


def _quality_rank(quality: str) -> int:
    match = re.search(r"(\d+)", quality or "")
    return int(match.group(1)) if match else 0


class VideoService:
    def __init__(self, client: HanimeClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings
        self.home_cache = AsyncTTLCache(maxsize=2, ttl=900, name="home")
        self.options_cache = AsyncTTLCache(maxsize=2, ttl=86400, name="options")
        self.search_cache = AsyncTTLCache(maxsize=256, ttl=1800, name="search")
        self.detail_cache = AsyncTTLCache(maxsize=256, ttl=3600, name="detail")
        self.comments_cache = AsyncTTLCache(maxsize=128, ttl=1800, name="comments")
        self.replies_cache = AsyncTTLCache(maxsize=256, ttl=3600, name="replies")
        self._tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def stream_play_url(url: str) -> str:
        return f"/api/media/stream?url={quote(url, safe='')}"

    def _build_streams(self, raw_streams: list[dict[str, str]]) -> tuple[list[VideoStream], str]:
        ordered = sorted(raw_streams, key=lambda item: _quality_rank(item.get("quality", "")), reverse=True)
        streams = [
            VideoStream(
                quality=item.get("quality") or "unknown",
                url=item["url"],
                play_url=self.stream_play_url(item["url"]),
            )
            for item in ordered
            if item.get("url")
        ]
        if not streams:
            return [], ""
        preferred = self.settings.default_quality
        default = next((s.quality for s in streams if s.quality == preferred), streams[0].quality)
        return streams, default

    # ------------------------------------------------------------------ 首页
    async def get_home(self) -> HomeData:
        async def build() -> HomeData:
            raw = await self.client.fetch_home()
            banners = [Banner(**item) for item in raw.get("banners", [])]
            sections = [HomeSection(**item) for item in raw.get("sections", [])]

            daily_task = asyncio.create_task(self.search(sort="本日排行", page=1))
            monthly_task = asyncio.create_task(self.search(sort="本月排行", page=1))
            self._tasks.update({daily_task, monthly_task})
            for task in (daily_task, monthly_task):
                task.add_done_callback(self._tasks.discard)

            daily: list[VideoItem] = []
            monthly: list[VideoItem] = []
            try:
                daily = (await daily_task).videos[:10]
            except Exception as exc:
                logger.warning("获取本日排行失败: %s", exc)
            try:
                monthly = (await monthly_task).videos[:10]
            except Exception as exc:
                logger.warning("获取本月排行失败: %s", exc)

            return HomeData(
                banners=banners,
                sections=sections,
                daily_rank=daily,
                monthly_rank=monthly,
            )

        return await self.home_cache.get_or_create("home", build)

    # ------------------------------------------------------------------ 搜索
    async def get_search_options(self) -> SearchOptions:
        async def build() -> SearchOptions:
            raw = await self.client.fetch_search_options()
            labels = raw.get("tag_labels", {})
            return SearchOptions(
                genres=[OptionItem(value=g, label=to_simplified(g)) for g in raw.get("genres", [])],
                sorts=[OptionItem(value=s, label=to_simplified(s)) for s in raw.get("sorts", [])],
                durations=[OptionItem(value=d, label=to_simplified(d)) for d in raw.get("durations", [])],
                tags=[
                    TagGroup(
                        category=to_simplified(category),
                        items=[
                            OptionItem(value=tag, label=to_simplified(labels.get(tag, tag)))
                            for tag in items
                        ],
                    )
                    for category, items in raw.get("tags", {}).items()
                ],
            )

        return await self.options_cache.get_or_create("options", build)

    async def _resolve_tags(self, tags: list[str]) -> list[str]:
        # 旧版链接存的是简体显示名。只替换唯一匹配的别名，原站表单值优先。
        try:
            options = await self.get_search_options()
        except UpstreamError:
            return tags
        values: set[str] = set()
        aliases: dict[str, set[str]] = {}
        for group in options.tags:
            for item in group.items:
                values.add(item.value)
                aliases.setdefault(item.label, set()).add(item.value)
        resolved = []
        for tag in tags:
            matches = aliases.get(tag)
            if tag not in values and matches and len(matches) == 1:
                tag = next(iter(matches))
            resolved.append(tag)
        return list(dict.fromkeys(resolved))

    async def search(
        self,
        *,
        query: Optional[str] = None,
        genre: Optional[str] = None,
        tags: Optional[list[str]] = None,
        duration: str = "",
        date: str = "",
        search_type: str = "",
        broad: bool = False,
        sort: Optional[str] = None,
        year: Optional[int] = None,
        month: Optional[int] = None,
        page: int = 1,
    ) -> SearchResult:
        tags = await self._resolve_tags(tags) if tags else []
        params = {
            "query": query or "",
            "genre": genre or "",
            "tags": tuple(tags),
            "duration": duration,
            "date": date,
            "type": search_type,
            "broad": bool(broad),
            "sort": sort or "",
            "year": year or 0,
            "month": month or 0,
            "page": int(page or 1),
        }
        key = f"search:{params}"

        async def build() -> SearchResult:
            raw = await self.client.fetch_search(
                query=query,
                genre=genre,
                tags=tags,
                duration=duration,
                date=date,
                search_type=search_type,
                broad=broad,
                sort=sort,
                year=year,
                month=month,
                page=page,
            )
            return SearchResult(
                page=raw.get("page", page),
                total_pages=raw.get("total_pages", 0),
                has_next=raw.get("has_next", False),
                videos=[VideoItem(**item) for item in raw.get("videos", [])],
            )

        return await self.search_cache.get_or_create(key, build)

    # ------------------------------------------------------------------ 详情 / 评论
    async def get_detail(self, video_id: str) -> VideoDetail:
        async def build() -> VideoDetail:
            raw = await self.client.fetch_detail(video_id)
            streams, default_quality = self._build_streams(raw.get("streams") or [])
            payload: dict[str, Any] = {**raw, "streams": streams, "default_quality": default_quality}
            return VideoDetail(**payload)

        return await self.detail_cache.get_or_create(f"detail:{video_id}", build)

    async def get_comments(self, video_id: str) -> list[VideoComment]:
        async def build() -> list[VideoComment]:
            raw = await self.client.fetch_comments(video_id)
            return [VideoComment(**item) for item in raw]

        return await self.comments_cache.get_or_create(f"comments:{video_id}", build)

    async def get_replies(self, comment_id: str) -> list[CommentReply]:
        async def build() -> list[CommentReply]:
            raw = await self.client.fetch_replies(comment_id)
            return [CommentReply(**item) for item in raw]

        return await self.replies_cache.get_or_create(f"replies:{comment_id}", build)

    # ------------------------------------------------------------------ 缓存管理
    def clear_cache(self) -> dict[str, int]:
        removed = {
            "home": self.home_cache.invalidate(),
            "options": self.options_cache.invalidate(),
            "search": self.search_cache.invalidate(),
            "detail": self.detail_cache.invalidate(),
            "comments": self.comments_cache.invalidate(),
            "replies": self.replies_cache.invalidate(),
        }
        return removed

    def cache_stats(self) -> list[dict[str, Any]]:
        return [
            cache.stats()
            for cache in (
                self.home_cache,
                self.options_cache,
                self.search_cache,
                self.detail_cache,
                self.comments_cache,
                self.replies_cache,
            )
        ]

    async def shutdown(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.clear_cache()
