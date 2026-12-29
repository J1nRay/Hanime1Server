"""解析器与文本工具的单元测试（基于构造的站点 HTML 夹具）。"""

from __future__ import annotations

import json

from bs4 import BeautifulSoup

from app.core import textutil
from app.scraper import parsing
from tests.conftest import load_fixture


def soup_of(name: str) -> BeautifulSoup:
    return BeautifulSoup(load_fixture(name), "lxml")


# --------------------------------------------------------------------------- 文本工具
def test_parse_view_count():
    assert textutil.parse_view_count("12.3萬次") == 123000
    assert textutil.parse_view_count("8,500次") == 8500
    assert textutil.parse_view_count("1.2千次") == 1200
    assert textutil.parse_view_count("560次") == 560
    assert textutil.parse_view_count("") == 0
    assert textutil.parse_view_count("暂无人观看") == 0


def test_sanitize_filename():
    assert textutil.sanitize_filename('a/b:c*d?"e<f>g|h') == "a b c d e f g h"
    assert textutil.sanitize_filename("  ..  ") == "video"
    assert len(textutil.sanitize_filename("长" * 300, max_length=50)) == 50
    assert textutil.sanitize_filename("", fallback="x") == "x"


def test_parse_date_and_strip_count():
    assert textutil.parse_date("2026/7/1") == "2026-07-01"
    assert textutil.parse_date("no date") == ""
    assert textutil.strip_trailing_count("巨乳 (123)") == "巨乳"
    assert textutil.strip_trailing_count("中文字幕（45）") == "中文字幕"


def test_to_simplified_available():
    # 环境已安装 OpenCC，繁体应被转换
    assert textutil.to_simplified("轉生之後最強勇者 第1話") == "转生之后最强勇者 第1话"


# --------------------------------------------------------------------------- 首页
def test_parse_home_banner():
    banner = parsing.parse_home_banner(soup_of("home.html"))
    assert banner is not None
    assert banner["video_id"] == "105000"
    assert "转生之后成为最强勇者" in banner["title"]
    assert banner["description"] == "人气新作，每周更新"
    assert "105000h..1pg" in banner["cover_url"]


def test_parse_home_sections():
    sections = parsing.parse_home_sections(soup_of("home.html"))
    assert [s["key"] for s in sections] == [
        "latest",
        "new_arrivals",
        "new_uploads",
        "popular",
        "short_anime",
    ]
    assert [s["title"] for s in sections] == ["最新里番", "最新上市", "最新上传", "他们在看", "泡面番"]

    latest = sections[0]
    assert latest["query"] == "genre=裏番&sort=最新上傳"
    assert len(latest["videos"]) == 2
    first = latest["videos"][0]
    assert first["video_id"] == "105001"
    assert first["title"] == "转生之后成为最强勇者 第1话"
    assert "105001h..1pg" in first["cover_url"]
    assert first["duration"] == "24:10"
    assert first["view_count"] == 123000
    assert first["like_rate"] == "98%"
    assert first["studio"]["name"] == "里番社团"
    assert first["studio"]["query"] == "genre=裏番社團"

    second = latest["videos"][1]
    assert second["video_id"] == "105002"
    assert second["view_count"] == 8500
    assert second["duration"] == "18:05"

    # 旧版卡片（链接在外层 a 上，标题带 title 属性）
    new_arrivals = sections[1]
    assert new_arrivals["videos"][0]["video_id"] == "105003"
    assert new_arrivals["videos"][0]["title"] == "新作 魔法少女的夜晚"
    assert "105003h..1pg" in new_arrivals["videos"][0]["cover_url"]

    # 旧版 related-doujin-videos 风格卡片
    popular = sections[3]
    assert popular["videos"][0]["video_id"] == "105005"
    assert popular["videos"][0]["title"] == "大家都在看 第五号"
    assert popular["videos"][0]["studio"]["name"] == "热门社"
    assert popular["videos"][0]["view_count"] == 34000

    # 无 studio 的卡片不报错
    assert sections[4]["videos"][0]["studio"] is None


# --------------------------------------------------------------------------- 搜索
def test_parse_search_results():
    result = parsing.parse_search_results(soup_of("search.html"), page=1)
    assert [v["video_id"] for v in result["videos"]] == ["107001", "107002", "107003"]
    assert result["total_pages"] == 12
    assert result["has_next"] is True
    assert result["videos"][0]["view_count"] == 25000

    page12 = parsing.parse_search_results(soup_of("search.html"), page=12)
    assert page12["total_pages"] == 12
    assert page12["has_next"] is False


def test_parse_search_results_empty():
    result = parsing.parse_search_results(soup_of("search_empty.html"), page=1)
    assert result["videos"] == []
    assert result["total_pages"] == 0
    assert result["has_next"] is False


def test_parse_search_options():
    options = parsing.parse_search_options(soup_of("search.html"))
    assert options["genres"] == ["裏番", "泡麵番", "3D動畫"]
    assert options["sorts"] == ["最新上傳", "本日排行", "本月排行"]
    assert list(options["tags"].keys()) == ["角色", "類型"]
    assert options["tags"]["角色"] == ["巨乳", "人妻"]
    assert options["tags"]["類型"] == ["中文字幕", "後宮", "無碼"]


# --------------------------------------------------------------------------- 详情
def test_parse_detail():
    detail = parsing.parse_detail(soup_of("detail.html"), "105001")
    assert detail is not None
    assert detail["video_id"] == "105001"
    assert detail["title"] == "转生之后成为最强勇者 第1话"
    assert "105001h..1pg" in detail["cover_url"]
    assert detail["subtitle"] == "第1话：转生之后"
    assert "描述文字" in detail["description"]
    assert detail["upload_date"] == "2026-07-01"
    assert detail["view_count"] == 123000

    assert detail["studio"]["name"] == "里番社团"
    assert detail["studio"]["query"] == "genre=裏番社團"
    assert detail["studio"]["icon_url"] == "https://vdownload.hembed.com/avatar/studio1.jpg"
    assert detail["video_type"]["name"] == "里番"
    assert detail["video_type"]["query"] == "genre=裏番"

    assert [s["quality"] for s in detail["streams"]] == ["720p", "1080p", "480p"]
    assert "1080p.mp4" in detail["streams"][1]["url"]

    assert [(t["name"], t["query"]) for t in detail["tags"]] == [
        ("巨乳", "tags%5B%5D=巨乳"),
        ("中文字幕", "tags%5B%5D=中文字幕"),
    ]
    assert detail["series_title"] == "勇者系列"
    assert [v["video_id"] for v in detail["series_videos"]] == ["105001", "105010"]
    # 相关推荐排除当前视频
    assert [v["video_id"] for v in detail["related_videos"]] == ["106001", "106002"]


def test_detail_lazy_sources_and_legacy_fallback():
    html = """
    <video id="player">
      <source data-src="https://cdn.example/a.mp4?a=1&amp;b=2" size="1080">
      <source data-src=" " src="https://cdn.example/b.mp4" size="720p">
      <source src="https://cdn.example/b.mp4" size="720">
    </video>
    """
    detail = parsing.parse_detail(BeautifulSoup(html, "lxml"), "1")
    assert detail["streams"] == [
        {"quality": "1080p", "url": "https://cdn.example/a.mp4?a=1&b=2"},
        {"quality": "720p", "url": "https://cdn.example/b.mp4"},
    ]


def test_parse_detail_returns_none_for_unknown_page():
    assert parsing.parse_detail(BeautifulSoup("<html><body><p>404</p></body></html>", "lxml"), "1") is None


# --------------------------------------------------------------------------- 评论
def test_parse_comments():
    payload = json.loads(load_fixture("comments.json"))
    comments = parsing.parse_comments(payload["comments"])
    assert len(comments) == 2
    first = comments[0]
    assert first["comment_id"] == "9001"
    assert "u1.jpg" in first["user_avatar"]
    assert first["username"] == "用戶甲"
    assert first["comment_time"] == "2026-07-02 12:30"
    assert first["comment_content"] == "這是一條測試評論"
    assert first["like_count"] == 5
    assert first["reply_count"] == 2

    second = comments[1]
    assert second["comment_id"] == ""
    assert second["username"] == "用戶乙"
    assert second["comment_content"] == "第二條評論，沒有回覆"
    assert second["like_count"] == 0
    assert second["reply_count"] == 0


def test_parse_comments_empty():
    assert parsing.parse_comments("") == []


def test_parse_replies():
    payload = json.loads(load_fixture("replies.json"))
    replies = parsing.parse_replies(payload["replies"], "9001")
    assert len(replies) == 2
    assert replies[0]["username"] == "用戶丙"
    assert replies[0]["reply_time"] == "2026-07-02 13:00"
    assert replies[0]["reply_content"] == "回覆內容一"
    assert replies[0]["like_count"] == 3
    assert "u3.jpg" in replies[0]["user_avatar"]
    assert replies[1]["username"] == "用戶丁"
    assert replies[1]["reply_content"] == "回覆內容二"
    assert replies[1]["like_count"] == 1
    assert parsing.parse_replies("", "9001") == []


# --------------------------------------------------------------------------- 杂项
def test_extract_video_id():
    assert parsing.extract_video_id("https://hanime1.me/watch?v=109795") == "109795"
    assert parsing.extract_video_id("/watch?v=109795&t=1") == "109795"
    assert (
        parsing.extract_video_id("https://vdownload.hembed.com/image/thumbnail/105277h..1pg?secure=x")
        == "105277"
    )
    assert parsing.extract_video_id("https://hanime1.me/search") == ""
    assert parsing.extract_video_id(None) == ""


def test_search_horizontal_and_link_cards():
    for html in [
        '<div class="content-padding-new"><div class="horizontal-card-new">'
        '<a href="/watch?v=39"><img data-src="https://example.org/39.jpg"></a>'
        '<h4 class="video-title">樣例</h4></div></div>',
        '<div class="home-rows-videos-wrapper"><a href="/watch?v=39">'
        '<img src="https://example.org/39.jpg"><div class="home-rows-videos-title">樣例</div></a></div>',
    ]:
        rows = parsing.parse_search_results(BeautifulSoup(html, "lxml"))["videos"]
        assert [(v["video_id"], v["title"], v["cover_url"]) for v in rows] == [
            ("39", "样例", "https://example.org/39.jpg")
        ]


def test_search_tag_values_and_selects():
    markup = """
        <div class="popover-option genre-option" data-value="全部">全部类型</div>
        <div class="popover-option genre-option" data-value="泡麵番">泡面番</div>
        <div class="popover-option hentai-duration-options-wrapper" data-value="10 分鐘 +"></div>
        <select name="sort"><option value="">全部</option><option value="本週排行">每周</option></select>
        <div id="tags"><div class="modal-body"><h5>分類</h5>
        <input type="checkbox" id="one" name="tags[]" value="無碼"><label for="one">无码 (38)</label>
        <label><input name="tags[]" value="有碼">有碼 (5)</label></div></div>
    """
    options = parsing.parse_search_options(BeautifulSoup(markup, "lxml"))
    assert options["tags"] == {"分類": ["無碼", "有碼"]}
    assert options["tag_labels"] == {"無碼": "无码"}
    assert options["sorts"] == ["本週排行"]
    assert options["genres"] == ["泡麵番"]
    assert options["durations"] == ["10 分鐘 +"]
