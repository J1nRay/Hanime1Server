"""备份与迁移测试：导出结构、下载、合并 / 覆盖导入、设置迁移与校验。"""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import container
from app.main import app

MAX_BACKUP_BYTES = 8 * 1024 * 1024


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "access_password", "")
    monkeypatch.setattr(s, "base_url", "https://hanime1.test")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "cf_bypass_url", "")
    monkeypatch.setattr(s, "use_proxy", False)
    monkeypatch.setattr(s, "proxy_url", "")
    monkeypatch.setattr(s, "use_download_proxy", False)
    monkeypatch.setattr(s, "download_proxy_url", "")
    monkeypatch.setattr(s, "cf_keepalive_enabled", True)
    monkeypatch.setattr(s, "cf_keepalive_interval", 600)
    monkeypatch.setattr(s, "max_concurrent_downloads", 3)
    monkeypatch.setattr(s, "download_speed_limit_kb", 0)
    monkeypatch.setattr(s, "speed_schedule_enabled", False)
    monkeypatch.setattr(s, "speed_schedule", [])
    monkeypatch.setattr(s, "download_segments", 4)
    monkeypatch.setattr(s, "auto_group_by_series", True)
    monkeypatch.setattr(s, "default_quality", "1080p")
    monkeypatch.setattr(s, "post_download_action", "none")
    monkeypatch.setattr(s, "post_download_delay_seconds", 60)
    monkeypatch.setattr(s, "webhook_enabled", False)
    monkeypatch.setattr(s, "webhook_url", "")
    monkeypatch.setattr(s, "webhook_format", "generic")
    monkeypatch.setattr(s, "webhook_events", ["completed", "failed", "all_completed"])
    monkeypatch.setattr(s, "log_level", "INFO")
    container.video_service.clear_cache()
    with TestClient(app) as test_client:
        yield test_client
    container.video_service.clear_cache()


def _snap(video_id: str, title: str = "", cover: str = "") -> dict:
    return {
        "video_id": video_id,
        "title": title or f"作品 {video_id}",
        "cover_url": cover or f"https://example.com/{video_id}.jpg",
        "duration": "22:00",
        "view_count": 1234,
        "like_rate": "95%",
    }


def _seed(client: TestClient) -> None:
    client.put("/api/library/favorites/3001", json=_snap("3001", "收藏一"))
    client.put("/api/library/favorites/3002", json=_snap("3002", "收藏二"))
    client.put("/api/library/watch-later/3003", json=_snap("3003", "稍后观看一"))
    client.put(
        "/api/library/history/3004",
        json={
            "title": "历史一",
            "cover_url": "https://example.com/3004.jpg",
            "duration_text": "22:00",
            "position": 120,
            "duration": 600,
            "finished": False,
        },
    )
    client.put(
        "/api/library/history/3005",
        json={"title": "历史二", "position": 0, "duration": 600, "finished": True},
    )
    playlist = client.post("/api/playlists", json={"name": "周末精选", "description": "慢慢看"}).json()
    client.post(f"/api/playlists/{playlist['id']}/items", json=_snap("3001", "收藏一"))
    client.post(f"/api/playlists/{playlist['id']}/items", json=_snap("3006", "作品六"))


def _backup_payload(**data) -> dict:
    return {
        "app": "Hanime1Server",
        "version": 1,
        "exported_at": "2026-12-26T00:00:00",
        "data": data,
    }


# --------------------------------------------------------------------------- 导出
def test_export_structure_and_downloads(client, tmp_path):
    _seed(client)

    info = client.get("/api/backup/info").json()
    assert info["version"] == 1
    assert info["counts"] == {
        "favorites": 2,
        "watch_later": 1,
        "history": 2,
        "playlists": 1,
        "playlist_items": 2,
    }
    assert info["last_export_at"] == ""
    assert info["last_import_at"] == ""
    assert info["db_size_bytes"] > 0
    assert info["db_path"].endswith("app.db")

    # 含设置导出
    resp = client.get("/api/backup/export", params={"include_settings": "true"})
    assert resp.status_code == 200
    disposition = resp.headers["content-disposition"]
    assert "attachment" in disposition and "hanime1server-backup-" in disposition and ".json" in disposition
    exported = resp.json()
    assert exported["app"] == "Hanime1Server" and exported["version"] == 1
    assert exported["exported_at"]
    assert exported["counts"] == info["counts"]

    data = exported["data"]
    assert {item["video_id"] for item in data["favorites"]} == {"3001", "3002"}
    assert all(item["added_at"] for item in data["favorites"])
    assert [item["video_id"] for item in data["watch_later"]] == ["3003"]

    history = {item["video_id"]: item for item in data["history"]}
    assert history["3004"]["position"] == 120
    assert history["3004"]["duration_seconds"] == 600
    assert history["3004"]["finished"] is False
    assert history["3005"]["finished"] is True
    assert history["3005"]["position"] == 0

    assert len(data["playlists"]) == 1
    playlist = data["playlists"][0]
    assert playlist["name"] == "周末精选" and playlist["description"] == "慢慢看"
    assert [item["video_id"] for item in playlist["items"]] == ["3001", "3006"]

    settings = data["settings"]
    assert settings["base_url"] == "https://hanime1.test"
    assert settings["default_quality"] == "1080p"
    assert settings["speed_schedule"] == []
    assert "access_password" not in settings
    assert "data_dir" not in settings and "env_file" not in settings

    # 默认不导出设置
    plain = client.get("/api/backup/export").json()
    assert "settings" not in plain["data"]
    # 导出会记录最近导出时间
    after = client.get("/api/backup/info").json()
    assert after["last_export_at"]

    # 数据库快照下载
    db_resp = client.get("/api/backup/database")
    assert db_resp.status_code == 200
    assert "hanime1server-db-" in db_resp.headers["content-disposition"]
    assert db_resp.headers["content-disposition"].endswith('.sqlite3"')
    assert db_resp.headers["x-database-size"] == str(len(db_resp.content))
    assert db_resp.content.startswith(b"SQLite format 3\x00")

    snapshot = tmp_path / "snapshot.sqlite3"
    snapshot.write_bytes(db_resp.content)
    conn = sqlite3.connect(snapshot)
    try:
        assert conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] == 2
        assert conn.execute("SELECT name FROM playlists").fetchone()[0] == "周末精选"
        assert conn.execute("SELECT COUNT(*) FROM watch_history").fetchone()[0] == 2
        assert conn.execute("SELECT value FROM meta WHERE key = 'last_backup_export_at'").fetchone()[0]
    finally:
        conn.close()


# --------------------------------------------------------------------------- 覆盖导入
def test_replace_import_roundtrip(client):
    _seed(client)
    backup = client.get("/api/backup/export").json()

    # 改动当前数据
    client.put("/api/library/favorites/9999", json=_snap("9999", "多余收藏"))
    client.delete("/api/library/favorites/3001")
    client.delete("/api/library/watch-later/3003")
    client.delete("/api/library/history/3004")
    extra = client.post("/api/playlists", json={"name": "临时合集"}).json()
    client.post(f"/api/playlists/{extra['id']}/items", json=_snap("8888"))
    client.delete("/api/playlists/1")

    resp = client.post(
        "/api/backup/import",
        json={"mode": "replace", "import_settings": False, "backup": backup},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["success"] is True and result["mode"] == "replace"
    assert result["imported"] == {
        "favorites": 2,
        "watch_later": 1,
        "history": 2,
        "playlists": 1,
        "playlist_items": 2,
    }
    assert result["skipped"] == {
        "favorites": 0,
        "watch_later": 0,
        "history": 0,
        "playlists": 0,
        "playlist_items": 0,
    }
    assert result["settings_applied"] is False
    assert result["message"] == (
        "覆盖导入完成：收藏 2 条、稍后观看 1 条、观看历史 2 条、播放列表 1 个（共 2 部作品）"
    )

    favorites = {item["video_id"]: item for item in client.get("/api/library/favorites").json()}
    assert set(favorites) == {"3001", "3002"}
    assert favorites["3001"]["title"] == "收藏一"

    assert [item["video_id"] for item in client.get("/api/library/watch-later").json()] == ["3003"]

    history = {item["video_id"]: item for item in client.get("/api/library/history").json()}
    assert set(history) == {"3004", "3005"}
    assert history["3004"]["position"] == 120
    assert history["3004"]["duration_seconds"] == 600
    assert history["3004"]["finished"] is False
    assert history["3005"]["finished"] is True

    playlists = client.get("/api/playlists").json()
    assert len(playlists) == 1 and playlists[0]["name"] == "周末精选"
    detail = client.get(f"/api/playlists/{playlists[0]['id']}").json()
    assert [item["video_id"] for item in detail["items"]] == ["3001", "3006"]
    assert [item["position"] for item in detail["items"]] == [0, 1]

    info = client.get("/api/backup/info").json()
    assert info["last_import_at"]
    assert info["counts"]["favorites"] == 2 and info["counts"]["playlists"] == 1

    # 重复覆盖导入幂等：不会产生重复合集
    again = client.post(
        "/api/backup/import",
        json={"mode": "replace", "import_settings": False, "backup": backup},
    ).json()
    assert again["imported"]["playlists"] == 1
    assert len(client.get("/api/playlists").json()) == 1


# --------------------------------------------------------------------------- 合并导入
def test_merge_import_skips_existing_and_appends(client):
    # 现有数据
    client.put("/api/library/favorites/3001", json=_snap("3001", "保留我"))
    client.put("/api/library/watch-later/3003", json=_snap("3003", "已有稍后"))
    client.put(
        "/api/library/history/3004",
        json={"title": "已有历史", "position": 50, "duration": 600, "finished": False},
    )
    existing_playlist = client.post("/api/playlists", json={"name": "周末精选"}).json()
    client.post(f"/api/playlists/{existing_playlist['id']}/items", json=_snap("3001", "现有条目"))
    client.post(f"/api/playlists/{existing_playlist['id']}/items", json=_snap("3009", "现有条目二"))

    backup = _backup_payload(
        favorites=[
            _snap("3001", "备份标题"),
            _snap("3002", "新收藏"),
            {"video_id": "", "title": "无 ID"},
            {"video_id": "bad id!", "title": "非法 ID"},
        ],
        watch_later=[_snap("3003", "备份稍后")],
        history=[
            {
                "video_id": "3004",
                "title": "备份历史",
                "position": 100,
                "duration_seconds": 600,
                "finished": False,
                "watched_at": "2026-01-01T00:00:00",
            },
            {
                "video_id": "3005",
                "title": "看完的历史",
                "position": 300,
                "duration_seconds": 600,
                "finished": True,
                "watched_at": "2026-01-02T00:00:00",
            },
            {"video_id": "bad id", "title": "非法"},
        ],
        playlists=[
            {
                "name": "周末精选",
                "description": "备份描述",
                "items": [
                    {"video_id": "3001", "title": "已存在"},
                    {"video_id": "3006", "title": "追加一"},
                    {"video_id": "3006", "title": "重复追加"},
                    {"video_id": "bad id", "title": "非法"},
                ],
            },
            {"name": "新合集", "items": [{"video_id": "3007", "title": "新合集作品"}]},
            {"name": "   ", "items": [{"video_id": "3008", "title": "无名合集"}]},
        ],
    )

    resp = client.post(
        "/api/backup/import",
        json={"mode": "merge", "import_settings": False, "backup": backup},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["mode"] == "merge"
    assert result["imported"] == {
        "favorites": 1,
        "watch_later": 0,
        "history": 1,
        "playlists": 1,
        "playlist_items": 2,
    }
    assert result["skipped"] == {
        "favorites": 3,
        "watch_later": 1,
        "history": 2,
        "playlists": 2,
        "playlist_items": 4,
    }
    assert "合并导入完成" in result["message"] and "跳过 12 项（已存在或无效）" in result["message"]

    favorites = {item["video_id"]: item for item in client.get("/api/library/favorites").json()}
    assert set(favorites) == {"3001", "3002"}
    assert favorites["3001"]["title"] == "保留我"

    later = client.get("/api/library/watch-later").json()
    assert [item["video_id"] for item in later] == ["3003"]
    assert later[0]["title"] == "已有稍后"

    history = {item["video_id"]: item for item in client.get("/api/library/history").json()}
    assert set(history) == {"3004", "3005"}
    assert history["3004"]["position"] == 50
    assert history["3004"]["title"] == "已有历史"
    assert history["3005"]["finished"] is True
    assert history["3005"]["position"] == 0

    summaries = {item["name"]: item for item in client.get("/api/playlists").json()}
    assert set(summaries) == {"周末精选", "新合集"}
    merged = client.get(f"/api/playlists/{summaries['周末精选']['id']}").json()
    assert [item["video_id"] for item in merged["items"]] == ["3001", "3009", "3006"]
    assert [item["position"] for item in merged["items"]] == [0, 1, 2]
    assert merged["description"] == ""
    fresh = client.get(f"/api/playlists/{summaries['新合集']['id']}").json()
    assert [item["video_id"] for item in fresh["items"]] == ["3007"]


# --------------------------------------------------------------------------- 设置迁移与校验
def test_import_settings_applies_and_persists(client):
    backup = _backup_payload(
        favorites=[_snap("3100", "设置导入")],
        settings={
            "default_quality": "720p",
            "max_concurrent_downloads": 5,
            "speed_schedule_enabled": True,
            "speed_schedule": [{"start": "22:00", "end": "08:00", "limit_kb": 256}],
            "webhook_enabled": False,
            "access_password": "hacked",
            "data_dir": "/evil/path",
            "unknown_field": 1,
        },
    )
    resp = client.post(
        "/api/backup/import",
        json={"mode": "merge", "import_settings": True, "backup": backup},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["settings_applied"] is True
    assert result["message"].endswith("已同时应用备份中的设置")
    assert result["imported"]["favorites"] == 1

    settings = client.get("/api/settings").json()
    assert settings["default_quality"] == "720p"
    assert settings["max_concurrent_downloads"] == 5
    assert settings["speed_schedule_enabled"] is True
    assert settings["speed_schedule"] == [{"start": "22:00", "end": "08:00", "limit_kb": 256}]
    assert settings["auth_enabled"] is False
    assert settings["data_dir"] != "/evil/path"

    env_text = container.settings.env_file.read_text(encoding="utf-8")
    assert "DEFAULT_QUALITY=720p" in env_text
    assert "MAX_CONCURRENT_DOWNLOADS=5" in env_text
    assert "SPEED_SCHEDULE_ENABLED=true" in env_text
    assert "SPEED_SCHEDULE='" in env_text
    assert "ACCESS_PASSWORD" not in env_text

    # 不勾选「同时导入设置」时不改变配置
    other = _backup_payload(settings={"default_quality": "480p"})
    second = client.post(
        "/api/backup/import",
        json={"mode": "merge", "import_settings": False, "backup": other},
    ).json()
    assert second["settings_applied"] is False
    assert client.get("/api/settings").json()["default_quality"] == "720p"


def test_import_validation_and_errors(client):
    # 非法设置：类型错误 → 400，且数据不会被导入
    bad_type = _backup_payload(
        favorites=[_snap("3200", "不应导入")],
        settings={"default_quality": "4k"},
    )
    resp = client.post(
        "/api/backup/import", json={"mode": "merge", "import_settings": True, "backup": bad_type}
    )
    assert resp.status_code == 400
    assert "备份中的设置项无效" in resp.json()["detail"]
    assert client.get("/api/library/favorites").json() == []

    # 语义校验失败 → 400，且数据不会被导入
    bad_semantic = _backup_payload(
        favorites=[_snap("3201", "不应导入")],
        settings={"webhook_enabled": True, "webhook_url": ""},
    )
    resp = client.post(
        "/api/backup/import", json={"mode": "merge", "import_settings": True, "backup": bad_semantic}
    )
    assert resp.status_code == 400
    assert "Webhook" in resp.json()["detail"]
    assert client.get("/api/library/favorites").json() == []

    # 非本应用 / 不支持的版本
    other_app = {"app": "OtherApp", "version": 1, "data": {"favorites": [_snap("3202")]}}
    assert client.post("/api/backup/import", json={"backup": other_app}).status_code == 400
    newer = {"app": "Hanime1Server", "version": 2, "data": {}}
    resp = client.post("/api/backup/import", json={"backup": newer})
    assert resp.status_code == 400 and "版本" in resp.json()["detail"]
    assert client.get("/api/library/favorites").json() == []

    # 结构错误
    assert client.post("/api/backup/import", json={"mode": "overwrite", "backup": {"data": {}}}).status_code == 422
    assert client.post("/api/backup/import", json={"mode": "merge", "backup": {"version": 1}}).status_code == 422
    assert client.post("/api/backup/import", json={"mode": "merge"}).status_code == 422

    # 空备份导入：成功且计数全 0
    empty = client.post("/api/backup/import", json={"mode": "merge", "backup": {"data": {}}}).json()
    assert empty["success"] is True
    assert empty["imported"] == {
        "favorites": 0,
        "watch_later": 0,
        "history": 0,
        "playlists": 0,
        "playlist_items": 0,
    }
    assert empty["skipped"]["favorites"] == 0
    assert "跳过" not in empty["message"]

    # 请求体过大 → 413
    huge = {"mode": "merge", "backup": {"data": {}}, "pad": "x" * (MAX_BACKUP_BYTES + 1024)}
    resp = client.post("/api/backup/import", json=huge)
    assert resp.status_code == 413
    assert "过大" in resp.json()["detail"]


def test_replace_rolls_back_if_settings_cannot_be_saved(client, monkeypatch):
    _seed(client)
    backup = client.get("/api/backup/export").json()
    backup["data"]["favorites"] = []
    backup["data"]["settings"] = {"default_quality": "480p"}

    def fail(*args):
        raise PermissionError("read only")

    monkeypatch.setattr("app.api.endpoints.settings_api.persist_settings", fail)
    result = client.post("/api/backup/import", json={"mode": "replace", "import_settings": True, "backup": backup})
    assert result.status_code == 500
    assert len(client.get("/api/library/favorites").json()) == 2


def test_merge_respects_existing_playlist_capacity(client):
    pid = client.post("/api/playlists", json={"name": "full"}).json()["id"]
    client.post(f"/api/playlists/{pid}/items", json=_snap("first"))
    playlist = {"name": "full", "items": [_snap(str(i)) for i in range(500)]}
    result = client.post("/api/backup/import", json={"backup": {"data": {"playlists": [playlist]}}})
    assert result.json()["skipped"]["playlist_items"] == 1
    summary = client.get("/api/playlists").json()[0]
    assert summary["item_count"] == 500
    assert summary["covers"] == [_snap(i)["cover_url"] for i in ("first", "0", "1", "2")]
    exported = client.get("/api/backup/export").json()
    assert len(exported["data"]["playlists"][0]["items"]) == 500
