"""API 层集成测试：使用 TestClient + 打桩的上游抓取，不依赖真实网络。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import container
from app.core.errors import UpstreamError
from app.main import app
from tests.conftest import WebhookReceiver, load_fixture


@pytest.fixture
def api(tmp_path, monkeypatch):
    """隔离数据目录/下载目录，并把上游抓取替换为夹具数据。"""
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "base_url", "https://hanime1.test")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "cf_bypass_url", "")
    monkeypatch.setattr(s, "use_proxy", False)
    monkeypatch.setattr(s, "use_download_proxy", False)
    monkeypatch.setattr(s, "default_quality", "1080p")
    monkeypatch.setattr(s, "webhook_enabled", False)
    monkeypatch.setattr(s, "webhook_url", "")
    monkeypatch.setattr(s, "webhook_format", "generic")
    monkeypatch.setattr(s, "webhook_events", ["completed", "failed", "all_completed"])
    monkeypatch.setattr(s, "post_download_action", "none")
    monkeypatch.setattr(s, "post_download_delay_seconds", 60)

    calls: list[dict] = []

    async def fake_get_text(url, params=None):
        calls.append({"url": url, "params": params})
        if "/watch" in url:
            return load_fixture("detail.html")
        if "/search" in url:
            param_map = dict(params or []) if not isinstance(params, dict) else params
            if param_map.get("query") == "没有结果" or str(param_map.get("page")) == "99":
                return load_fixture("search_empty.html")
            return load_fixture("search.html")
        return load_fixture("home.html")

    async def fake_get_json(url, params=None):
        calls.append({"url": url, "params": params})
        name = "comments.json" if "loadComment" in url else "replies.json"
        return json.loads(load_fixture(name))

    monkeypatch.setattr(container.fetcher, "get_text", fake_get_text)
    monkeypatch.setattr(container.fetcher, "get_json", fake_get_json)
    container.video_service.clear_cache()

    with TestClient(app) as client:
        yield client, calls

    container.video_service.clear_cache()


# --------------------------------------------------------------------------- 系统
def test_health(api):
    client, _ = api
    resp = client.get("/api/system/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"]


# --------------------------------------------------------------------------- 视频
def test_home(api):
    client, _ = api
    resp = client.get("/api/videos/home")
    assert resp.status_code == 200
    body = resp.json()
    assert body["banners"][0]["video_id"] == "105000"
    assert len(body["sections"]) == 5
    assert body["sections"][0]["key"] == "latest"
    assert len(body["daily_rank"]) == 3
    assert len(body["monthly_rank"]) == 3
    assert body["daily_rank"][0]["video_id"] == "107001"


def test_home_served_from_cache(api):
    client, calls = api
    assert client.get("/api/videos/home").status_code == 200
    home_calls = [c for c in calls if c["url"].rstrip("/").endswith("hanime1.test")]
    before = len(calls)
    assert client.get("/api/videos/home").status_code == 200
    # 首页有缓存：第二次请求不再抓取首页与排行（排行请求也走搜索缓存）
    assert len(calls) == before
    assert len(home_calls) == 1


def test_search_passes_params_upstream(api):
    client, calls = api
    resp = client.get(
        "/api/videos/search",
        params={"query": "勇者", "genre": "裏番", "tags": ["巨乳", "中文字幕"], "sort": "本日排行", "broad": "true", "year": 2026, "month": 7, "page": 2},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_pages"] == 12
    assert body["page"] == 2
    assert body["has_next"] is True
    assert [v["video_id"] for v in body["videos"]] == ["107001", "107002", "107003"]

    search_call = next(c for c in calls if "/search" in c["url"] and "tags[]" in [k for k, _ in (c["params"] or [])])
    params = dict(search_call["params"])
    assert params["query"] == "勇者"
    assert params["genre"] == "裏番"
    assert [v for k, v in search_call["params"] if k == "tags[]"] == ["巨乳", "中文字幕"]
    assert params["sort"] == "本日排行"
    assert params["broad"] == "on"
    assert params["year"] == "2026"
    assert params["month"] == "7"
    assert params["page"] == "2"


def test_search_empty_results(api):
    client, _ = api
    resp = client.get("/api/videos/search", params={"query": "没有结果", "page": 1})
    assert resp.status_code == 200
    body = resp.json()
    assert body["videos"] == []
    assert body["total_pages"] == 0


def test_search_options(api):
    client, _ = api
    resp = client.get("/api/videos/search/options")
    assert resp.status_code == 200
    body = resp.json()
    assert [g["value"] for g in body["genres"]] == ["裏番", "泡麵番", "3D動畫"]
    assert body["genres"][0]["label"] == "里番"
    assert body["sorts"][0]["label"] == "最新上传"
    assert [g["category"] for g in body["tags"]] == ["角色", "类型"]
    assert body["tags"][1]["items"][0]["value"] == "中文字幕"


def test_video_detail(api):
    client, _ = api
    resp = client.get("/api/videos/105001")
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "转生之后成为最强勇者 第1话"
    assert body["subtitle"] == "第1话：转生之后"
    assert body["view_count"] == 123000
    assert body["studio"]["name"] == "里番社团"
    assert body["tags"][0]["name"] == "巨乳"
    assert body["series_title"] == "勇者系列"
    assert [v["video_id"] for v in body["series_videos"]] == ["105001", "105010"]
    assert [v["video_id"] for v in body["related_videos"]] == ["106001", "106002"]

    streams = body["streams"]
    assert [s["quality"] for s in streams] == ["1080p", "720p", "480p"]
    assert body["default_quality"] == "1080p"
    assert streams[0]["url"].startswith("https://vdownload.hembed.com/")
    assert streams[0]["play_url"].startswith("/api/media/stream?url=")
    assert "1080p.mp4" in streams[0]["play_url"]


def test_video_detail_404_on_bad_id(api):
    client, _ = api
    assert client.get("/api/videos/bad$id").status_code == 404


def test_video_comments_and_replies(api):
    client, _ = api
    resp = client.get("/api/videos/105001/comments")
    assert resp.status_code == 200
    comments = resp.json()
    assert len(comments) == 2
    assert comments[0]["username"] == "用戶甲"
    assert comments[0]["comment_id"] == "9001"
    assert comments[0]["reply_count"] == 2

    resp = client.get("/api/videos/comments/9001/replies")
    assert resp.status_code == 200
    replies = resp.json()
    assert [r["reply_content"] for r in replies] == ["回覆內容一", "回覆內容二"]


def test_upstream_error_returns_502(api, monkeypatch):
    client, _ = api

    async def broken(url, params=None):
        raise UpstreamError("上游站点不可达")

    monkeypatch.setattr(container.fetcher, "get_text", broken)
    container.video_service.clear_cache()
    resp = client.get("/api/videos/home")
    assert resp.status_code == 502
    assert "上游站点不可达" in resp.json()["detail"]


def test_media_allowlist_rejects_foreign_host(api):
    client, _ = api
    assert client.get("/api/media/image", params={"url": "https://evil.example.com/a.jpg"}).status_code == 400
    assert client.get("/api/media/stream", params={"url": "https://evil.example.com/a.mp4"}).status_code == 400


# --------------------------------------------------------------------------- 资料库
def test_library_flow(api):
    client, _ = api
    video_id = "105001"
    snapshot = {"title": "转生之后成为最强勇者 第1话", "cover_url": "https://x/cover.jpg", "duration": "24:10", "view_count": 123000, "like_rate": "98%"}

    status = client.get(f"/api/library/status/{video_id}").json()
    assert status == {"favorited": False, "watch_later": False, "history": None}

    # 收藏
    resp = client.put(f"/api/library/favorites/{video_id}", json=snapshot)
    assert resp.status_code == 200
    assert resp.json()["video_id"] == video_id
    assert resp.json()["added_at"]
    favorites = client.get("/api/library/favorites").json()
    assert len(favorites) == 1 and favorites[0]["title"] == snapshot["title"]

    # 稍后观看
    assert client.put(f"/api/library/watch-later/{video_id}", json=snapshot).status_code == 200
    assert len(client.get("/api/library/watch-later").json()) == 1

    # 观看进度
    resp = client.put(f"/api/library/history/{video_id}", json={"position": 120, "duration": 600, "finished": False})
    assert resp.status_code == 200
    history = client.get("/api/library/history").json()
    assert len(history) == 1
    assert history[0]["position"] == 120
    assert history[0]["duration_seconds"] == 600
    assert history[0]["finished"] is False
    assert history[0]["title"] == snapshot["title"]
    assert history[0]["duration"] == "24:10"

    status = client.get(f"/api/library/status/{video_id}").json()
    assert status["favorited"] and status["watch_later"]
    assert status["history"]["position"] == 120
    queued = client.get("/api/library/watch-later").json()[0]
    assert (queued["watch_position"], queued["watch_duration"], queued["watch_finished"]) == (120, 600, False)

    # 更新进度为看完
    resp = client.put(f"/api/library/history/{video_id}", json={"position": 599, "duration": 600, "finished": False})
    assert resp.json()["finished"] is True
    assert resp.json()["position"] == 0

    assert client.get("/api/library/watch-later").json()[0]["watch_finished"] is True
    # 删除
    assert client.delete(f"/api/library/favorites/{video_id}").json()["removed"] is True
    assert client.delete(f"/api/library/watch-later/{video_id}").json()["removed"] is True
    assert client.delete(f"/api/library/history/{video_id}").json()["removed"] is True
    assert client.get("/api/library/history").json() == []

    # 清空历史
    client.put(f"/api/library/history/{video_id}", json={"position": 10, "duration": 100})
    assert client.delete("/api/library/history").json()["removed"] == 1
    assert client.get("/api/library/history").json() == []


# --------------------------------------------------------------------------- 设置
def test_settings_update_and_persist(api):
    client, _ = api
    original = client.get("/api/settings").json()
    assert original["base_url"] == "https://hanime1.test"
    assert original["default_quality"] == "1080p"

    try:
        resp = client.put("/api/settings", json={"default_quality": "720p", "max_concurrent_downloads": 2, "download_speed_limit_kb": 512})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["settings"]["default_quality"] == "720p"
        assert body["settings"]["max_concurrent_downloads"] == 2
        assert body["settings"]["download_speed_limit_kb"] == 512

        env_file = container.settings.env_file
        content = env_file.read_text(encoding="utf-8")
        assert "DEFAULT_QUALITY=720p" in content
        assert "MAX_CONCURRENT_DOWNLOADS=2" in content
        assert "DOWNLOAD_SPEED_LIMIT_KB=512" in content
    finally:
        client.put("/api/settings", json={"default_quality": "1080p", "max_concurrent_downloads": 3, "download_speed_limit_kb": 0})


def test_settings_rejects_invalid_base_url(api):
    client, _ = api
    resp = client.put("/api/settings", json={"base_url": "ftp://bad"})
    assert resp.status_code == 400


def test_clear_cache(api):
    client, _ = api
    client.get("/api/videos/home")
    resp = client.post("/api/settings/clear-cache")
    assert resp.status_code == 200
    assert resp.json()["success"] is True
    assert resp.json()["removed"]["home"] >= 1


# --------------------------------------------------------------------------- 下载任务（接口层）
def test_download_list_initially_empty(api):
    client, _ = api
    assert client.get("/api/downloads").json() == []


def test_download_action_missing_task(api):
    client, _ = api
    for action in ("pause", "priority_up", "priority_down"):
        resp = client.post("/api/downloads/action", json={"video_id": "nope", "action": action})
        assert resp.status_code == 200
        assert resp.json()["success"] is False
    assert client.post("/api/downloads/action", json={"video_id": "nope", "action": "bogus"}).status_code == 422


def test_download_file_not_found(api):
    client, _ = api
    assert client.get("/api/downloads/file/nope").status_code == 404


def test_download_batch_empty_and_validation(api):
    client, _ = api
    # 没有任务时批量操作也应有明确结果
    for action in ("pause_all", "resume_all", "clear_completed"):
        resp = client.post("/api/downloads/batch", json={"action": action})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True and body["affected"] == 0 and body["message"]

    assert client.post("/api/downloads/batch", json={"action": "bogus"}).status_code == 422
    assert client.post("/api/downloads/start-batch", json={"video_ids": []}).status_code == 422
    assert client.post("/api/downloads/start-batch", json={}).status_code == 422


def test_stats_includes_storage(api):
    client, _ = api
    resp = client.get("/api/system/stats")
    assert resp.status_code == 200
    storage = resp.json()["storage"]
    assert storage["downloads_file_count"] == 0
    assert storage["downloads_size_bytes"] == 0
    assert storage["disk_total_bytes"] > 0
    assert 0 <= storage["disk_used_percent"] <= 100
    assert storage["disk_free_bytes"] > 0


def test_health_exposes_auth_flag(api):
    client, _ = api
    health = client.get("/api/system/health").json()
    assert health["auth_enabled"] is False
    assert client.get("/api/settings").json()["auth_enabled"] is False


# --------------------------------------------------------------------------- 限速时段 / 队列排序 / 历史批量删除
def test_settings_speed_schedule_validation_and_persist(api):
    client, _ = api
    from app.core.schedule import parse_schedule

    schedule = [
        {"start": "22:00", "end": "08:00", "limit_kb": 128},
        {"start": "12:00", "end": "14:00", "limit_kb": 0},
    ]
    try:
        resp = client.put("/api/settings", json={"speed_schedule_enabled": True, "speed_schedule": schedule})
        assert resp.status_code == 200
        body = resp.json()["settings"]
        assert body["speed_schedule_enabled"] is True
        assert body["speed_schedule"] == schedule
        assert "effective_speed_limit_kb" in body

        env_text = container.settings.env_file.read_text(encoding="utf-8")
        assert "SPEED_SCHEDULE_ENABLED=true" in env_text
        assert "SPEED_SCHEDULE='" in env_text
        assert '"limit_kb":128' in env_text
        # 持久化到 .env 的 JSON 可被重新解析
        raw_value = next(
            line.split("=", 1)[1] for line in env_text.splitlines() if line.startswith("SPEED_SCHEDULE=")
        )
        assert parse_schedule(raw_value.strip("'")) == schedule

        # 时段重叠 / 首尾相同 -> 400
        overlap = client.put(
            "/api/settings",
            json={
                "speed_schedule": [
                    {"start": "22:00", "end": "08:00", "limit_kb": 100},
                    {"start": "07:00", "end": "09:00", "limit_kb": 100},
                ]
            },
        )
        assert overlap.status_code == 400
        assert "重叠" in overlap.json()["detail"]
        same = client.put(
            "/api/settings", json={"speed_schedule": [{"start": "10:00", "end": "10:00", "limit_kb": 100}]}
        )
        assert same.status_code == 400
        assert "不能相同" in same.json()["detail"]
        # 非法时间格式 / 负数限速 -> 422
        assert (
            client.put(
                "/api/settings", json={"speed_schedule": [{"start": "25:00", "end": "08:00", "limit_kb": 100}]}
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/api/settings", json={"speed_schedule": [{"start": "22:00", "end": "08:00", "limit_kb": -1}]}
            ).status_code
            == 422
        )

        speed = client.get("/api/system/stats").json()["speed_limit"]
        assert speed["schedule_enabled"] is True
        assert speed["base_kb"] == container.settings.download_speed_limit_kb
        assert isinstance(speed["effective_kb"], int) and speed["server_time"]
        assert len(speed["server_time"]) == 5
    finally:
        client.put("/api/settings", json={"speed_schedule_enabled": False, "speed_schedule": []})


def test_history_batch_delete(api):
    client, _ = api
    for vid in ("h1", "h2", "h3"):
        resp = client.put(
            f"/api/library/history/{vid}", json={"title": f"作品 {vid}", "position": 10, "duration": 100}
        )
        assert resp.status_code == 200
    assert len(client.get("/api/library/history").json()) == 3

    resp = client.post("/api/library/history/batch-delete", json={"video_ids": ["h1", "h3", "h1", "missing", " "]})
    assert resp.status_code == 200
    assert resp.json() == {"success": True, "removed": 2}
    remaining = [item["video_id"] for item in client.get("/api/library/history").json()]
    assert remaining == ["h2"]

    again = client.post("/api/library/history/batch-delete", json={"video_ids": ["h1"]}).json()
    assert again["removed"] == 0
    assert client.post("/api/library/history/batch-delete", json={"video_ids": []}).status_code == 422
    client.delete("/api/library/history")
    assert client.get("/api/library/history").json() == []


def test_download_reorder_validation(api):
    client, _ = api
    assert client.put("/api/downloads/order", json={"video_ids": []}).status_code == 422
    resp = client.put("/api/downloads/order", json={"video_ids": ["nope"]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False and body["records"] == [] and body["message"]


# --------------------------------------------------------------------------- 通知 / 收尾动作
def test_settings_notification_and_power_fields_persist(api):
    client, _ = api
    try:
        bad = client.put("/api/settings", json={"webhook_enabled": True})
        assert bad.status_code == 400
        assert "Webhook 地址" in bad.json()["detail"]
        bad_url = client.put("/api/settings", json={"webhook_url": "ftp://hook"})
        assert bad_url.status_code == 400
        assert "http://" in bad_url.json()["detail"]
        assert client.put("/api/settings", json={"post_download_action": "reboot"}).status_code == 422
        assert client.put("/api/settings", json={"post_download_delay_seconds": 99999}).status_code == 422
        assert client.put("/api/settings", json={"webhook_format": "slack"}).status_code == 422

        payload = {
            "webhook_enabled": True,
            "webhook_url": "http://127.0.0.1:9999/hook",
            "webhook_format": "dingtalk",
            "webhook_events": ["completed", "all_completed", "completed"],
            "post_download_action": "shutdown",
            "post_download_delay_seconds": 120,
        }
        resp = client.put("/api/settings", json=payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()["settings"]
        assert body["webhook_enabled"] is True
        assert body["webhook_url"] == payload["webhook_url"]
        assert body["webhook_format"] == "dingtalk"
        assert body["webhook_events"] == ["completed", "all_completed"]
        assert body["post_download_action"] == "shutdown"
        assert body["post_download_delay_seconds"] == 120

        env_text = container.settings.env_file.read_text(encoding="utf-8")
        assert "WEBHOOK_ENABLED=true" in env_text
        assert "WEBHOOK_URL=http://127.0.0.1:9999/hook" in env_text
        assert "WEBHOOK_FORMAT=dingtalk" in env_text
        assert "WEBHOOK_EVENTS=completed,all_completed" in env_text
        assert "POST_DOWNLOAD_ACTION=shutdown" in env_text
        assert "POST_DOWNLOAD_DELAY_SECONDS=120" in env_text

        saved = client.get("/api/settings").json()
        assert saved["webhook_events"] == ["completed", "all_completed"]
        assert saved["post_download_action"] == "shutdown"
    finally:
        client.put(
            "/api/settings",
            json={
                "webhook_enabled": False,
                "webhook_url": "",
                "webhook_format": "generic",
                "webhook_events": ["completed", "failed", "all_completed"],
                "post_download_action": "none",
                "post_download_delay_seconds": 60,
            },
        )


def test_settings_test_webhook_endpoint(api):
    client, _ = api
    receiver = WebhookReceiver()
    try:
        resp = client.post("/api/settings/test-webhook", json={"url": receiver.url})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert "测试通知已发送" in body["message"]
        assert len(receiver.requests) == 1
        assert receiver.requests[0]["body"]["event"] == "test"

        assert client.post("/api/settings/test-webhook", json={"url": "ftp://bad"}).status_code == 400
        assert client.post("/api/settings/test-webhook", json={"url": ""}).status_code == 400
    finally:
        receiver.close()


def test_download_power_status_and_cancel_without_pending(api):
    client, _ = api
    status = client.get("/api/downloads/power").json()
    assert status["pending"] is False
    assert status["pending_action"] is None and status["deadline"] is None
    assert status["supported_actions"] == ["none", "sleep", "shutdown"]
    assert status["action"] in ("none", "sleep", "shutdown")
    resp = client.post("/api/downloads/power/cancel")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False and "没有待执行" in body["message"]


def test_settings_reject_multiline_and_preserve_live_state_on_write_failure(api, monkeypatch):
    client, _ = api
    settings = container.settings
    assert client.put("/api/settings", json={"base_url": "https://example.org\nnew=value"}).status_code == 400
    settings.env_file.write_text("# keep\n", encoding="utf-8")

    def fail_replace(*args):
        raise PermissionError("read only")

    monkeypatch.setattr(type(settings.env_file), "replace", fail_replace)
    response = client.put("/api/settings", json={"default_quality": "480p"})
    assert response.status_code == 500
    assert settings.default_quality == "1080p"
    assert settings.env_file.read_text(encoding="utf-8") == "# keep\n"


def test_changed_quality_invalidates_cached_detail(api):
    client, _ = api
    url = "/api/videos/105001"
    assert client.get(url).json()["default_quality"] == "1080p"
    assert client.put("/api/settings", json={"default_quality": "480p"}).status_code == 200
    assert client.get(url).json()["default_quality"] == "480p"


def test_startup_failure_releases_resources(tmp_path, monkeypatch):
    async def fail():
        raise RuntimeError("scheduler unavailable")

    monkeypatch.setattr(container.settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(container.settings, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(container.settings, "cf_keepalive_enabled", False)
    monkeypatch.setattr(container.scheduler_service, "start", fail)
    with pytest.raises(RuntimeError, match="scheduler unavailable"):
        with TestClient(app):
            pass
    assert not container.db.connected
    assert container.download_manager._ticker_task is None


def test_category_search_form_and_duration_cache(api):
    from urllib.parse import parse_qsl, urlsplit

    from app.core.fetcher import merge_params

    client, calls = api
    path = "/api/videos/search?query=&type=&genre=裏番&tags%5B%5D=無碼&sort=&date=&duration="
    assert client.get(path).json()["videos"]
    target = merge_params(calls[-1]["url"], calls[-1]["params"])
    assert parse_qsl(urlsplit(target).query, keep_blank_values=True) == [
        ("query", ""), ("type", ""), ("genre", "裏番"), ("tags[]", "無碼"),
        ("sort", ""), ("date", ""), ("duration", ""),
    ]
    count = len(calls)
    for duration in ["10 分鐘 +", "10 分鐘 +", "0 - 20 分鐘"]:
        res = client.get("/api/videos/search", params={
            "genre": "裏番", "tags": "無碼", "duration": duration,
        })
        assert res.status_code == 200
        args = calls[-1]["params"]
        url = merge_params(calls[-1]["url"], args)
        assert ("duration", duration) in parse_qsl(urlsplit(url).query)
    assert len(calls) == count + 2


@pytest.mark.parametrize("html", [
    "<html><title>Unavailable</title></html>",
    '<div id="home-rows-wrapper"><a href="/watch?v=42">unknown card</a></div>',
])
def test_unknown_search_markup_not_cached_as_empty(api, monkeypatch, html):
    client, _ = api

    async def get_html(*args, **kwargs):
        return html

    with monkeypatch.context() as patch:
        patch.setattr(container.fetcher, "get_text", get_html)
        assert client.get("/api/videos/search?genre=裏番").status_code == 502
    assert client.get("/api/videos/search?genre=裏番").json()["videos"]


def test_hot_tag_uses_form_value_and_old_links_share_cache(api):
    client, calls = api
    path = "/api/videos/search"
    options = client.get(path + "/options").json()
    tag = options["tags"][1]["items"][-1]
    assert tag == {"label": "无码", "value": "無碼"}

    old = client.get(path, params={"tags": ["无码", "無碼", "后宫", "未收录"], "query": "无码"})
    assert old.json()["videos"]
    assert [v for k, v in calls[-1]["params"] if k == "tags[]"] == ["無碼", "後宮", "未收录"]
    assert dict(calls[-1]["params"])["query"] == "无码"
    count = len(calls)
    current = client.get(path, params={"tags[]": [tag["value"], "後宮", "未收录"], "query": "无码"})
    assert current.json() == old.json()
    assert len(calls) == count


def test_search_tag_options_unavailable_keeps_input(api, monkeypatch):
    from app.core.errors import UpstreamError

    client, calls = api

    async def unavailable():
        raise UpstreamError("筛选项暂时不可用")

    monkeypatch.setattr(container.video_service, "get_search_options", unavailable)
    response = client.get("/api/videos/search", params={"tags": "無碼"})
    assert response.json()["videos"]
    assert ("tags[]", "無碼") in calls[-1]["params"]


def test_download_directory_local_only_and_open_record(api, tmp_path, monkeypatch):
    from app.api.endpoints import downloads
    from app.schemas.download import DownloadRecord
    from dotenv import dotenv_values

    client, _ = api
    local = {"host": "localhost:8000", "origin": "http://localhost:8000"}
    root = tmp_path / "custom #1"
    patch = {"download_dir": str(root)}
    assert client.put("/api/settings", headers=local, json=patch).status_code == 403
    pc = TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 1234))
    assert pc.put("/api/settings", headers={"origin": "https://other.test"}, json=patch).status_code == 403
    for unsafe in ["relative", str(tmp_path), str(tmp_path / "data")]:
        assert pc.put("/api/settings", headers=local, json={"download_dir": unsafe}).status_code == 400
    res = pc.put("/api/settings", headers=local, json=patch)
    assert res.status_code == 200 and root.is_dir()
    assert res.json()["settings"]["download_dir"] == str(root)
    assert dotenv_values(container.settings.env_file)["DOWNLOAD_DIR"] == root.as_posix()
    target = root / "series" / "file.mp4"
    target.parent.mkdir()
    target.write_bytes(b"video")
    record = DownloadRecord(video_id="123", status="completed", filename="series/file.mp4")
    monkeypatch.setitem(container.download_manager._records, "123", record)
    opened = []
    monkeypatch.setattr(downloads, "open_folder", opened.append)
    uri = "/api/downloads/folder/123"
    assert pc.post(uri).status_code == 403
    assert pc.post(uri, headers=local).status_code == 200
    record.filename = "../outside.mp4"
    assert pc.post(uri, headers=local).status_code == 404
    assert opened == [target.parent]


def test_directory_picker_requires_local_origin_and_does_not_save(api, monkeypatch, tmp_path):
    from app.api.endpoints import settings_api

    client, _ = api
    url = "/api/settings/pick-directory"
    headers = {"origin": "http://localhost:8000", "host": "localhost:8000"}
    pc = TestClient(app, base_url=headers["origin"], client=("127.0.0.1", 1234))
    folder = tmp_path / "电影 #1"
    original = container.settings.download_dir
    calls = []

    def choose(current):
        calls.append(current)
        return str(folder) if len(calls) == 1 else None

    monkeypatch.setattr(settings_api, "pick_directory", choose)
    assert client.post(url, headers=headers).status_code == 403
    assert pc.post(url).status_code == 403
    assert pc.post(url, headers={"origin": "https://example.com"}).status_code == 403
    assert not calls
    assert pc.post(url, headers=headers).json() == {"path": str(folder)}
    assert pc.post(url, headers=headers).json() == {"path": None}
    assert calls == [original, original]
    assert container.settings.download_dir == original
    assert not folder.exists() and not container.settings.env_file.exists()


def test_system_directory_picker(monkeypatch, tmp_path):
    import subprocess

    from app.core import download_paths
    from app.core.errors import AppError

    current = tmp_path / "用户 $dir #1"
    selected = tmp_path / "新 视频"
    monkeypatch.setattr(download_paths, "folder_picker_available", lambda: True)

    def run(command, **opts):
        assert opts["env"]["H1_DIALOG_DIR"] == str(current)
        with pytest.raises(AppError) as busy:
            download_paths.pick_directory(current)
        assert busy.value.status_code == 409
        return subprocess.CompletedProcess(command, 0, f"{selected}\r\n".encode())

    monkeypatch.setattr(subprocess, "run", run)
    assert download_paths.pick_directory(current) == str(selected)
    def timeout(command, **opts):
        raise subprocess.TimeoutExpired(command, opts["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(AppError) as expired:
        download_paths.pick_directory(current)
    assert expired.value.status_code == 408
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, b""))
    assert download_paths.pick_directory(current) is None
    monkeypatch.setattr(download_paths, "folder_picker_available", lambda: False)
    with pytest.raises(AppError) as unavailable:
        download_paths.pick_directory(current)
    assert unavailable.value.status_code == 503
