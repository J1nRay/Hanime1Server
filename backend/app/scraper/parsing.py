"""上游站点 HTML 解析器。

站点存在新旧两套模板混用的情况，这里的选择器都做了多级回退：
1. 优先匹配新版语义化选择器；
2. 再回退到旧版卡片结构；
3. 最后用通用特征（watch?v= 链接、img、title 文本）兜底。
所有解析函数都是纯函数，输入 BeautifulSoup 文档或 HTML 片段，输出普通 dict / list。
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional
from urllib.parse import parse_qs, unquote

from bs4 import BeautifulSoup, Tag

from app.core.textutil import (
    clean_text,
    parse_date,
    parse_view_count,
    strip_trailing_count,
    to_simplified,
)

WATCH_ID_RE = re.compile(r"[?&]v=([^&#]+)")
THUMB_ID_RE = re.compile(r"/image/thumbnail/(\d+)")
DURATION_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")
DATE_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")
VIEWS_DATE_RE = re.compile(
    r"([\d.,]+\s*(?:萬|万|千)?)\s*次\s*(?:(\d{4})[-/.](\d{1,2})[-/.](\d{1,2}))?"
)
BG_URL_RE = re.compile(r'url\((["\']?)([^)"\']+)\1\)')

CARD_CLASS_HINTS = (
    "video-item-container",
    "horizontal-card",
    "playlist-video-card",
    "related-doujin-videos",
    "home-rows-videos-div",
)

# 首页分区：按 genre 关键词匹配，输出稳定的 key 与中文标题
HOME_SECTION_RULES: list[dict[str, str]] = [
    {"match": "裏番", "key": "latest", "label": "最新里番"},
    {"match": "最新上市", "key": "new_arrivals", "label": "最新上市"},
    {"match": "最新上傳", "key": "new_uploads", "label": "最新上传"},
    {"match": "他們在看", "key": "popular", "label": "他们在看"},
    {"match": "AI生成", "key": "ai_generated", "label": "AI生成"},
    {"match": "泡麵番", "key": "short_anime", "label": "泡面番"},
]


# --------------------------------------------------------------------------- 通用小工具
def extract_video_id(url: str | None) -> str:
    """从 watch?v=xxx 或缩略图 URL /image/thumbnail/123xxx 中提取视频 ID。"""
    if not url:
        return ""
    match = WATCH_ID_RE.search(url) or THUMB_ID_RE.search(url)
    return match.group(1) if match else ""


def _img_src(img: Tag | None) -> str:
    if img is None:
        return ""
    for attr in ("src", "data-src", "data-original", "data-lazy-src"):
        value = (img.get(attr) or "").strip()
        if value.startswith("http"):
            return value
    return ""


def _query(href: str | None) -> str:
    if not href or "?" not in href:
        return ""
    return href.split("?", 1)[1]


def _query_param(query: str, name: str) -> str:
    """从原始查询串中取第一个同名参数（兼容 URL 编码）。"""
    for key, values in parse_qs(query, keep_blank_values=True).items():
        if key == name and values:
            return values[0]
    # parse_qs 已解码；与原文比较一次，兼容键名被编码的情况
    for part in query.split("&"):
        if "=" in part:
            raw_key, raw_value = part.split("=", 1)
            if unquote(raw_key) == name:
                return unquote(raw_value.replace("+", " "))
    return ""


def dedupe_videos(videos: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 video_id 去重并保持顺序。"""
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for video in videos:
        if not video:
            continue
        video_id = video.get("video_id")
        if not video_id or video_id in seen:
            continue
        seen.add(video_id)
        result.append(video)
    return result


# --------------------------------------------------------------------------- 视频卡片
def _is_card_tag(tag: Tag) -> bool:
    classes = " ".join(tag.get("class") or [])
    return any(hint in classes for hint in CARD_CLASS_HINTS)


def _collect_cards(root: Tag) -> list[Tag]:
    """查找 root 下所有视频卡片容器；没有时回退到旧版 div[title]。"""
    cards = [t for t in root.find_all(True) if _is_card_tag(t)]
    if _is_card_tag(root):
        cards.insert(0, root)
    if cards:
        return cards
    return [t for t in root.find_all("div", attrs={"title": True})]


def _card_link(tag: Tag) -> str:
    """卡片的详情链接：优先 a.video-link / a.overlay，其次任意 watch?v= 链接，最后父级 <a>。"""
    if tag.name == "a" and "watch?v=" in tag.get("href", ""):
        return tag["href"]
    anchors = tag.find_all("a", href=True)
    for anchor in anchors:
        href = anchor["href"]
        if "watch?v=" in href:
            classes = " ".join(anchor.get("class") or [])
            if "video-link" in classes or "overlay" in classes:
                return href
    for anchor in anchors:
        if "watch?v=" in anchor["href"]:
            return anchor["href"]
    parent = tag.find_parent("a", href=True)
    return parent["href"] if parent else ""


def _card_title(tag: Tag) -> str:
    selectors = (
        '[class*="video-title"]',
        '[class*="card-mobile-title"]',
        '[class*="home-rows-videos-title"]',
        "div.title",
        "h4",
        "h5",
        ".title",
        '[class*="title"]',
    )
    for selector in selectors:
        element = tag.select_one(selector)
        if element:
            text = clean_text(element.get_text(" ", strip=True))
            if text:
                return text
    titled = tag.find(attrs={"title": True})
    if titled is not None and clean_text(titled.get("title")):
        return clean_text(titled.get("title"))
    img = tag.find("img", alt=True)
    return clean_text(img.get("alt")) if img else ""


def _card_cover(tag: Tag) -> str:
    img = (
        tag.select_one("img.main-thumb")
        or tag.select_one('img[src*="thumbnail"]')
        or tag.find("img")
    )
    return _img_src(img)


def _card_duration(tag: Tag) -> str:
    for element in tag.select('[class*="duration"]'):
        text = clean_text(element.get_text(" ", strip=True))
        if DURATION_RE.match(text):
            return text
    return ""


def _card_stats(tag: Tag) -> tuple[str, int]:
    """返回 (点赞率, 观看次数)。"""
    like_rate = ""
    view_count = 0

    # 新版：stats-container 下的 stat-item
    for item in tag.select('[class*="stats-container"] [class*="stat-item"]'):
        text = clean_text(item.get_text(" ", strip=True))
        if not like_rate:
            match = re.search(r"(\d+)\s*%", text)
            if match:
                like_rate = f"{match.group(1)}%"
                continue
        if text and not view_count and "次" in text:
            view_count = parse_view_count(text)

    # 旧版：card-mobile-duration 同时承载点赞率 / 观看数
    if not like_rate or not view_count:
        for element in tag.select('[class*="card-mobile-duration"], [class*="stats"]'):
            text = clean_text(element.get_text(" ", strip=True))
            if not like_rate:
                match = re.search(r"(\d+)\s*%", text)
                if match:
                    like_rate = f"{match.group(1)}%"
                    continue
            if not view_count and "次" in text:
                view_count = parse_view_count(text)

    # 兜底：任意包含 "次" 的简短文本
    if not view_count:
        for element in tag.select("span, div"):
            if element.find(True):  # 只看叶子节点
                continue
            text = clean_text(element.get_text(" ", strip=True))
            if "次" in text and len(text) < 20:
                view_count = parse_view_count(text)
                if view_count:
                    break
    return like_rate, view_count


def _card_studio(tag: Tag) -> dict[str, str] | None:
    element = (
        tag.select_one('[class*="subtitle"] a')
        or tag.select_one('[class*="meta-author"] a')
        or tag.select_one('a[class*="card-mobile-user"]')
        or tag.select_one('[class*="author"] a')
    )
    if not element:
        return None
    full_text = clean_text(element.get_text(" ", strip=True))
    name = full_text.split("•")[0].strip() if "•" in full_text else full_text
    if not name:
        return None
    href = element.get("href") or ""
    return {
        "name": to_simplified(name),
        "query": _query(href),
        "url": href,
        "icon_url": "",
    }


def parse_card(tag: Tag) -> Optional[dict[str, Any]]:
    """解析单个视频卡片，返回 VideoItem 字典；无法识别时返回 None。"""
    link = _card_link(tag)
    video_id = extract_video_id(link)
    if not video_id:
        return None

    title = _card_title(tag)
    if not title and tag.get("title"):
        title = clean_text(tag.get("title"))
    like_rate, view_count = _card_stats(tag)

    return {
        "video_id": video_id,
        "title": to_simplified(title),
        "cover_url": _card_cover(tag),
        "duration": _card_duration(tag),
        "view_count": view_count,
        "like_rate": like_rate,
        "studio": _card_studio(tag),
    }


# --------------------------------------------------------------------------- 首页
def parse_home_banner(soup: BeautifulSoup) -> Optional[dict[str, Any]]:
    """解析首页头图（Banner）。"""
    wrapper = soup.select_one("#home-banner-wrapper")
    if wrapper is None:
        return None

    title_el = wrapper.select_one("h1") or wrapper.select_one("h2")
    desc_el = wrapper.select_one("h4") or wrapper.select_one("p")
    title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
    description = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""

    cover = ""
    video_id = ""
    scope: list[Tag] = [wrapper]
    for sibling in wrapper.find_previous_siblings():
        if isinstance(sibling, Tag):
            scope.append(sibling)
            if len(scope) >= 4:
                break

    for node in scope:
        if not cover:
            img = node.find("img")
            if img:
                cover = _img_src(img)
            if not cover:
                match = BG_URL_RE.search(node.get("style") or "")
                if match:
                    cover = match.group(2)
        if not video_id:
            anchor = node.find("a", href=re.compile(r"watch\?v="))
            if anchor:
                video_id = extract_video_id(anchor["href"])

    if not video_id:
        video_id = extract_video_id(cover)
    if not video_id and not title:
        return None

    return {
        "video_id": video_id,
        "title": to_simplified(title),
        "description": to_simplified(description),
        "cover_url": cover,
    }


def _match_section_rule(*texts: str) -> Optional[dict[str, str]]:
    for rule in HOME_SECTION_RULES:
        target = to_simplified(rule["match"])
        for text in texts:
            if not text:
                continue
            simplified = to_simplified(text)
            if target and (simplified in target or target in simplified):
                return rule
    return None


def _is_title_link(tag: Tag) -> bool:
    if tag.name == "a" and "horizontal-row-title" in (tag.get("class") or []):
        return True
    return tag.select_one("a.horizontal-row-title") is not None


def parse_home_sections(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """解析首页各分区（最新里番、最新上市……）。"""
    wrapper = soup.select_one("#home-rows-wrapper") or soup
    title_links = wrapper.select("a.horizontal-row-title")
    sections: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for index, link in enumerate(title_links):
        query = _query(link.get("href"))
        genre = _query_param(query, "genre")
        label_text = clean_text(link.get_text(" ", strip=True))
        rule = _match_section_rule(genre, label_text)

        if rule:
            key, label = rule["key"], rule["label"]
        else:
            key = f"section_{index}"
            label = to_simplified(genre or label_text) or "推荐"

        raw_videos: list[dict[str, Any]] = []
        for sibling in link.find_next_siblings():
            if not isinstance(sibling, Tag):
                continue
            if _is_title_link(sibling):
                break
            for card in _collect_cards(sibling):
                video = parse_card(card)
                if video:
                    raw_videos.append(video)

        videos = dedupe_videos(raw_videos)[:12]
        if not videos or key in seen_keys:
            continue
        seen_keys.add(key)
        sections.append({"key": key, "title": label, "query": query, "videos": videos})

    return sections


# --------------------------------------------------------------------------- 搜索
def parse_search_results(soup: BeautifulSoup, page: int = 1) -> dict[str, Any]:
    """解析搜索结果页。"""
    wrapper = soup.select_one(".content-padding-new") or soup.select_one("#home-rows-wrapper") or soup
    videos = dedupe_videos(
        video for card in _collect_cards(wrapper) if (video := parse_card(card))
    )
    if not videos:
        # 精简布局直接用 a 包裹封面，有时页面另有空的首页容器。
        scope = soup.select_one(".home-rows-videos-wrapper") or wrapper
        videos = dedupe_videos(
            video for link in scope.select('a[href*="watch?v="]')
            if link.find("img") and (video := parse_card(link))
        )

    total_pages = 0
    pagination = soup.select_one("ul.pagination")
    if pagination is not None:
        numbers = [
            int(text)
            for li in pagination.find_all("li")
            if (text := clean_text(li.get_text(" ", strip=True))).isdigit()
        ]
        if numbers:
            total_pages = max(numbers)
    if total_pages == 0 and videos:
        total_pages = page

    return {
        "page": page,
        "total_pages": total_pages,
        "has_next": total_pages > page,
        "videos": videos,
    }


def parse_search_options(soup: BeautifulSoup) -> dict[str, Any]:
    """解析搜索页的筛选项：影片类型、排序方式、标签分类。"""

    def _options(name: str) -> list[str]:
        result: list[str] = []
        selector = (
            f'#{name}-modal .hentai-sort-options, select[name="{name}"] option, '
            f'input[type="radio"][name="{name}"], .popover-option.{name}-option[data-value], '
            f'.popover-option.hentai-{name}-options-wrapper[data-value]'
        )
        for element in soup.select(selector):
            value = element.get("value", element.get("data-value", element.get_text(" ", strip=True)))
            text = clean_text(value)
            if text and text != "全部" and text not in result:
                result.append(text)
        return result

    genres = _options("genre")
    sorts = _options("sort")
    durations = _options("duration")

    tag_groups: dict[str, list[str]] = {}
    tag_labels: dict[str, str] = {}
    tags_root = soup.select_one("#tags, #tags-modal, #tag-modal") or soup
    inputs = {el["id"]: el for el in soup.select('input[id][name^="tags"]')}
    current = "标签"
    seen_values: set[str] = set()
    for element in tags_root.select("h5, label"):
        text = clean_text(element.get_text(" ", strip=True))
        if element.name == "h5":
            current = text or "标签"
            continue
        control = element.select_one('input[name^="tags"]') or inputs.get(element.get("for"))
        if control is None and (tags_root is soup or element.find("input")):
            continue
        value = clean_text(control.get("value")) if control else ""
        label = strip_trailing_count(text)
        value = value or label
        if label and label != value:
            tag_labels[value] = label
        if value and value not in tag_groups.setdefault(current, []):
            tag_groups[current].append(value)
            seen_values.add(value)

    for control in soup.select('input[name^="tags"]:not([type="hidden"])'):
        value = clean_text(control.get("value"))
        if value and value not in seen_values:
            tag_groups.setdefault("标签", []).append(value)
            seen_values.add(value)

    return {"genres": genres, "sorts": sorts, "durations": durations, "tags": tag_groups, "tag_labels": tag_labels}


# --------------------------------------------------------------------------- 详情页
def _extract_streams(player: Tag | None) -> list[dict[str, str]]:
    if player is None:
        return []
    streams: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for source in player.find_all("source"):
        src = (source.get("data-src") or "").strip() or (source.get("src") or "").strip()
        if not src or src in seen_urls:
            continue
        seen_urls.add(src)
        size = clean_text(source.get("size") or "")
        if size and not size.lower().endswith("p"):
            quality = f"{size}p"
        else:
            quality = size or "unknown"
        streams.append({"quality": quality, "url": src})
    return streams


def _extract_studio(soup: BeautifulSoup) -> tuple[dict[str, str], dict[str, str]]:
    """返回 (发行商, 影片类型)。"""
    studio = {"name": "", "query": "", "icon_url": "", "url": ""}
    video_type = {"name": "", "query": ""}

    name_el = soup.select_one("#video-artist-name")
    if name_el is None:
        return studio, video_type

    anchor = name_el if name_el.name == "a" else name_el.find("a")
    target = anchor or name_el
    studio["name"] = to_simplified(clean_text(target.get_text(" ", strip=True)))
    href = target.get("href") or ""
    studio["url"] = href
    studio["query"] = _query(href)

    # 头像：参考结构为 #video-user-avatar 后一个兄弟 img
    avatar_el = soup.select_one("#video-user-avatar")
    if avatar_el is not None:
        img = avatar_el.find_next_sibling("img")
        if img is not None:
            studio["icon_url"] = _img_src(img)
    if not studio["icon_url"]:
        img = name_el.find("img") or name_el.find_next_sibling("img")
        if img is not None:
            studio["icon_url"] = _img_src(img)

    # 影片类型：跟在发行商名称后的兄弟 <a>
    type_el = name_el.find_next_sibling("a")
    if type_el is not None:
        video_type["name"] = to_simplified(clean_text(type_el.get_text(" ", strip=True)))
        video_type["query"] = _query(type_el.get("href"))

    return studio, video_type


def _extract_description_panel(soup: BeautifulSoup) -> dict[str, Any]:
    """解析描述面板：观看次数、上传日期、副标题、描述。"""
    result = {"views_str": "", "upload_date": "", "subtitle": "", "description": ""}
    panel = soup.select_one("#player-div-wrapper .video-description-panel") or soup.select_one(
        ".video-description-panel"
    )
    if panel is not None:
        for div in panel.find_all("div", recursive=False):
            classes = " ".join(div.get("class") or [])
            text = clean_text(div.get_text(" ", strip=True))
            if not text:
                continue
            if "video-caption-text" in classes:
                result["description"] = text
            elif "hidden-xs" in classes:
                match = VIEWS_DATE_RE.search(text)
                if match:
                    result["views_str"] = match.group(1)
                    if match.group(2):
                        result["upload_date"] = (
                            f"{int(match.group(2)):04d}-{int(match.group(3)):02d}-{int(match.group(4)):02d}"
                        )
                else:
                    result["upload_date"] = result["upload_date"] or parse_date(text)
                    if "次" in text:
                        result["views_str"] = result["views_str"] or text.split("次")[0]
            elif not result["subtitle"] and not div.select('a[href*="/user/"]'):
                # 跳过含"上传者"链接的行，第一条纯文本行即副标题
                result["subtitle"] = text

    if not result["description"]:
        meta = soup.select_one('meta[name="description"]') or soup.select_one(
            'meta[property="og:description"]'
        )
        if meta is not None:
            result["description"] = clean_text(meta.get("content"))
    return result


def _extract_tags(soup: BeautifulSoup) -> list[dict[str, str]]:
    tags: list[dict[str, str]] = []
    seen: set[str] = set()
    for anchor in soup.select('.single-video-tag a[href*="tags"]'):
        name = strip_trailing_count(clean_text(anchor.get_text(" ", strip=True)))
        if not name or name in seen:
            continue
        seen.add(name)
        tags.append({"name": to_simplified(name), "query": _query(anchor.get("href"))})
    return tags


def _extract_series(soup: BeautifulSoup) -> tuple[str, list[dict[str, Any]]]:
    series_title = ""
    for selector in (
        "#playlist-top-block h4 a",
        "#playlist-top-block h4",
        ".video-playlist-wrapper h4 a",
        ".video-playlist-wrapper h4",
    ):
        element = soup.select_one(selector)
        if element is None:
            continue
        text = clean_text(element.get_text(" ", strip=True))
        text = re.sub(r"^(?:播放)?(?:清單|清单)\s*[:：]?\s*", "", text)
        if text:
            series_title = to_simplified(text)
            break

    cards: list[Tag] = soup.select("#playlist-scroll .playlist-video-card")
    if not cards:
        cards = soup.select(
            "#playlist-scroll .multiple-link-wrapper, #player-div-wrapper .multiple-link-wrapper"
        )
    series_videos = dedupe_videos(
        video for card in cards if (video := parse_card(card))
    )
    return series_title, series_videos


def parse_detail(soup: BeautifulSoup, video_id: str) -> Optional[dict[str, Any]]:
    """解析视频详情页；无法识别为视频页时返回 None。"""
    player = soup.select_one("video#player") or soup.select_one("video")

    title = ""
    title_el = soup.select_one("#shareBtn-title")
    if title_el is not None:
        title = clean_text(title_el.get_text(" ", strip=True))
    if not title:
        og_title = soup.select_one('meta[property="og:title"]')
        if og_title is not None:
            title = clean_text(og_title.get("content"))
    if not title:
        h1 = soup.select_one("h1")
        if h1 is not None:
            title = clean_text(h1.get_text(" ", strip=True))

    streams = _extract_streams(player)
    cover = (player.get("poster") if player is not None else "") or ""
    if not cover:
        og_image = soup.select_one('meta[property="og:image"]')
        if og_image is not None:
            cover = og_image.get("content") or ""

    if not streams and not title:
        return None

    studio, video_type = _extract_studio(soup)
    panel = _extract_description_panel(soup)

    related_scope = soup.select_one("#related-tabcontent")
    related_videos: list[dict[str, Any]] = []
    if related_scope is not None:
        related_videos = dedupe_videos(
            video
            for card in _collect_cards(related_scope)
            if (video := parse_card(card)) and video["video_id"] != video_id
        )

    series_title, series_videos = _extract_series(soup)

    return {
        "video_id": video_id,
        "title": to_simplified(title),
        "subtitle": to_simplified(panel["subtitle"]),
        "description": to_simplified(panel["description"]),
        "cover_url": cover,
        "upload_date": panel["upload_date"],
        "view_count": parse_view_count(panel["views_str"]),
        "studio": studio,
        "video_type": video_type,
        "tags": _extract_tags(soup),
        "streams": streams,
        "series_title": series_title,
        "series_videos": series_videos,
        "related_videos": related_videos,
    }


# --------------------------------------------------------------------------- 评论
_USER_TIME_TAIL_RE = re.compile(
    r"\s+(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}[^\s]*"
    r"|.*前"
    r"|\d+\s*(?:秒|分鐘|分钟|小時|小时|天|週|周|個月|个月|年)前)\s*$"
)


def _split_user_time(element: Tag | None) -> tuple[str, str]:
    """从 "用户名 2026-01-02 12:00" 之类的文本中拆分用户名和评论时间。"""
    if element is None:
        return "", ""
    anchor = element.find("a")
    source = anchor or element
    text = clean_text(source.get_text(" ", strip=True))
    if not text:
        return "", ""

    match = _USER_TIME_TAIL_RE.search(text)
    if match:
        username = text[: match.start()].strip()
        when = match.group(1).strip()
        if username:
            return username, when

    span = element.find("span")
    if span is not None:
        span_text = clean_text(span.get_text(" ", strip=True))
        if span_text and span_text in text:
            username = clean_text(text.replace(span_text, " ", 1))
            if username:
                return username, span_text
    return text, ""


def _fragment(inner_html: str) -> BeautifulSoup:
    return BeautifulSoup(f"<html><body>{inner_html}</body></html>", "lxml")


def _extract_like_count(wrapper: Tag) -> int:
    """从评论底部的点赞区域提取点赞数。

    兼容两种写法：图标字体（span 文本为 "thumb_up"）与图标 class 带 thumb_up。
    """
    thumb: Tag | None = wrapper.select_one('[class*="thumb_up"]')
    if thumb is None:
        for element in wrapper.find_all(["span", "i", "div"]):
            if element.find(True):
                continue
            if clean_text(element.get_text()) == "thumb_up":
                thumb = element
                break
    if thumb is None:
        return 0

    container = thumb.find_parent("div") or wrapper
    for span in reversed(container.find_all("span")):
        if span is thumb or "thumb_up" in (span.get_text() or ""):
            continue
        digits = re.findall(r"-?\d+", span.get_text())
        if digits:
            return max(int(digits[0]), 0)
    digits = re.findall(r"-?\d+", container.get_text(" "))
    return max(int(digits[0]), 0) if digits else 0


def parse_comments(inner_html: str) -> list[dict[str, Any]]:
    """解析评论 HTML 片段（/loadComment 返回的 comments 字段）。"""
    if not inner_html or not inner_html.strip():
        return []
    soup = _fragment(inner_html)
    comments: list[dict[str, Any]] = []

    for wrapper in soup.select("#comment-like-form-wrapper"):
        try:
            comment_id = ""
            btn = wrapper.select_one("[data-commentid]")
            if btn is not None:
                comment_id = btn.get("data-commentid") or ""

            # 头像、用户名、正文都在前面的兄弟节点中
            siblings = [s for s in wrapper.find_previous_siblings() if isinstance(s, Tag)][:2]
            avatar = ""
            for sibling in siblings:
                img = sibling.find("img")
                if img is not None:
                    avatar = _img_src(img)
                    if avatar:
                        break

            info_el: Tag | None = None
            content_el: Tag | None = None
            for sibling in siblings:
                texts = sibling.select(".comment-index-text")
                if len(texts) >= 2:
                    info_el, content_el = texts[0], texts[1]
                    break
                if len(texts) == 1 and info_el is None:
                    info_el = texts[0]

            username, comment_time = _split_user_time(info_el)
            comment_content = (
                clean_text(content_el.get_text(" ", strip=True)) if content_el is not None else ""
            )
            if not username and not comment_content:
                continue

            like_count = _extract_like_count(wrapper)

            reply_count = 0
            reply_btn = wrapper.select_one('[class*="load-replies-btn"]')
            if reply_btn is not None:
                digits = re.findall(r"\d+", reply_btn.get_text())
                if digits:
                    reply_count = int(digits[0])

            comments.append(
                {
                    "comment_id": comment_id,
                    "user_avatar": avatar,
                    "username": username,
                    "comment_time": comment_time,
                    "comment_content": comment_content,
                    "like_count": like_count,
                    "reply_count": reply_count,
                }
            )
        except Exception:  # pragma: no cover - 单条评论解析失败不影响其余评论
            continue
    return comments


def parse_replies(inner_html: str, comment_id: str) -> list[dict[str, Any]]:
    """解析评论回复 HTML 片段（/loadReplies 返回的 replies 字段）。"""
    if not inner_html or not inner_html.strip():
        return []
    soup = _fragment(inner_html)
    container = soup.select_one(f"#reply-start-{comment_id}") or soup.select_one(
        '[id^="reply-start-"]'
    )
    if container is None:
        return []

    direct_divs = container.find_all("div", recursive=False)
    replies: list[dict[str, Any]] = []
    for index in range(0, len(direct_divs), 2):
        content_div = direct_divs[index]
        like_div = direct_divs[index + 1] if index + 1 < len(direct_divs) else None

        img = content_div.find("img")
        texts = content_div.select(".comment-index-text")
        info_el = texts[0] if texts else None
        content_el = texts[1] if len(texts) > 1 else None
        username, reply_time = _split_user_time(info_el)
        reply_content = (
            clean_text(content_el.get_text(" ", strip=True)) if content_el is not None else ""
        )
        if not reply_content and not username:
            continue

        like_count = 0
        if like_div is not None:
            for span in like_div.select("span"):
                style = (span.get("style") or "").replace(" ", "")
                if "display:none" in style:
                    continue
                digits = re.findall(r"-?\d+", span.get_text())
                if digits:
                    like_count = max(int(digits[0]), 0)
                    break

        replies.append(
            {
                "user_avatar": _img_src(img),
                "username": username,
                "reply_time": reply_time,
                "reply_content": reply_content,
                "like_count": like_count,
            }
        )
    return replies
