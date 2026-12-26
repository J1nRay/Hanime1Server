"""上游站点客户端：组合抓取器与解析器，输出结构化 dict。"""

from __future__ import annotations

import logging
from typing import Any, Optional

from bs4 import BeautifulSoup

from app.config import Settings
from app.core.errors import NotFoundError, UpstreamError
from app.core.fetcher import Fetcher
from app.scraper.parsing import (
    parse_comments,
    parse_detail,
    parse_home_banner,
    parse_home_sections,
    parse_replies,
    parse_search_options,
    parse_search_results,
)

logger = logging.getLogger(__name__)


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html or "", "lxml")


class HanimeClient:
    def __init__(self, fetcher: Fetcher, settings: Settings) -> None:
        self.fetcher = fetcher
        self.settings = settings

    def _url(self, path: str) -> str:
        return f"{self.settings.base_url.rstrip('/')}/{path.lstrip('/')}"

    # ------------------------------------------------------------------ 首页
    async def fetch_home(self) -> dict[str, Any]:
        html = await self.fetcher.get_text(self._url("/"))
        soup = _soup(html)
        banner = parse_home_banner(soup)
        sections = parse_home_sections(soup)
        if not banner and not sections:
            raise UpstreamError("首页解析失败：未找到预期的页面结构（上游可能改版或返回了异常页面）")
        return {"banners": [banner] if banner else [], "sections": sections}

    # ------------------------------------------------------------------ 搜索
    async def fetch_search_options(self) -> dict[str, Any]:
        html = await self.fetcher.get_text(self._url("/search"))
        options = parse_search_options(_soup(html))
        if not any(options.values()):
            raise UpstreamError("搜索筛选解析失败：未找到筛选项")
        return options

    async def fetch_search(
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
        extra: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        # 与搜索表单一致，重复的 tags[] 和时长里的字面加号交给 merge_params 编码。
        if not date and year:
            date = f"{year} 年" + (f" {month} 月" if month else "")
        params = [("query", query or ""), ("type", search_type), ("genre", genre or "")]
        params.extend(("tags[]", tag) for tag in (tags or []) if tag)
        params.extend([("sort", sort or ""), ("date", date), ("duration", duration)])
        if broad:
            params.append(("broad", "on"))
        if year:
            params.append(("year", str(year)))
        if month:
            params.append(("month", str(month)))
        for key, value in (extra or {}).items():
            params.append((key, value))
        if page and page > 1:
            params.append(("page", str(page)))

        html = await self.fetcher.get_text(self._url("/search"), params)
        soup = _soup(html)
        result = parse_search_results(soup, page=page)
        if not result["videos"]:
            wrapper = soup.select_one(".content-padding-new, #home-rows-wrapper, .home-rows-videos-wrapper")
            if wrapper and wrapper.select_one('a[href*="watch?v="]'):
                raise UpstreamError("搜索结果中存在视频链接，但未能识别卡片，请检查上游页面结构")
            if not wrapper and not soup.select_one('form[action*="search"], #tags, .search-empty'):
                raise UpstreamError("上游未返回可识别的搜索页面，请检查访问状态或稍后重试")
        return result

    # ------------------------------------------------------------------ 详情 / 评论
    async def fetch_detail(self, video_id: str) -> dict[str, Any]:
        html = await self.fetcher.get_text(self._url("/watch"), {"v": video_id})
        detail = parse_detail(_soup(html), video_id)
        if detail is None:
            raise NotFoundError(f"未找到视频 {video_id}，或该页面结构无法识别")
        return detail

    async def fetch_comments(self, video_id: str) -> list[dict[str, Any]]:
        payload = await self.fetcher.get_json(
            self._url("/loadComment"),
            {"id": video_id, "type": "video", "content": "comment-tablink"},
        )
        inner = payload.get("comments") if isinstance(payload, dict) else ""
        return parse_comments(inner or "")

    async def fetch_replies(self, comment_id: str) -> list[dict[str, Any]]:
        payload = await self.fetcher.get_json(
            self._url("/loadReplies"), {"id": comment_id}
        )
        inner = payload.get("replies") if isinstance(payload, dict) else ""
        return parse_replies(inner or "", comment_id)


__all__ = ["HanimeClient"]
