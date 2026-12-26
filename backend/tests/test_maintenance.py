"""数据体检与清理测试：问题识别、安全清理、未关联文件保护与幂等。"""

from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import container
from app.main import app

COVER_2001 = "https://example.com/2001.svg"


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "access_password", "")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "cf_bypass_url", "")
    container.video_service.clear_cache()
    with TestClient(app) as test_client:
        yield test_client, tmp_path
    container.video_service.clear_cache()


def _snap(video_id: str, title: str = "", cover: str = "") -> dict:
    return {
        "video_id": video_id,
        "title": title or f"作品 {video_id}",
        "cover_url": cover or f"https://example.com/{video_id}.jpg",
        "duration": "22:00",
        "view_count": 100,
        "like_rate": "95%",
    }


def _write(path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _exec(db_path, sql: str, params=()) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def test_healthy_database_report(client):
    c, _ = client
    report = c.get("/api/maintenance/report").json()
    assert report["healthy"] is True
    assert report["issue_count"] == 0
    assert report["reclaimable_bytes"] == 0
    assert report["last_cleanup_at"] == ""
    assert report["counts"]["downloads_total"] == 0
    assert report["counts"]["download_files"] == 0
    assert report["counts"]["image_cache_files"] == 0
    assert report["counts"]["db_size_bytes"] > 0
    assert report["samples"] == {
        "missing_downloads": [],
        "temp_files": [],
        "orphan_files": [],
        "unused_images": [],
        "broken_records": [],
    }


def test_detect_and_cleanup_all_issue_types(client):
    c, tmp_path = client
    download_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    image_cache = data_dir / "cache" / "images"

    # ---- 下载目录与服务端数据 ----
    _write(download_dir / "good (105001).mp4", b"a" * 100)
    _write(download_dir / "series" / "active.mp4", b"b" * 30)
    _write(download_dir / "leftover.tmp", b"c" * 10)
    _write(download_dir / "nested" / "partial.part", b"d" * 20)
    _write(download_dir / "untracked.mp4", b"e" * 40)
    _write(download_dir / "series" / "random.bin", b"f" * 60)

    db_path = data_dir / "app.db"
    for video_id, title, filename, status, downloaded in [
        ("105001", "已下载好", "good (105001).mp4", "completed", 100),
        ("105002", "正在下载", "series/active.mp4", "downloading", 30),
        ("105003", "丢失的任务", "gone (105003).mp4", "completed", 100),
    ]:
        _exec(
            db_path,
            "INSERT INTO downloads (video_id, title, filename, status, downloaded, total_size, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, '2026-12-26', '2026-12-26')",
            (video_id, title, filename, status, downloaded, downloaded),
        )

    # ---- 资料库：有效收藏（带封面缓存）+ 损坏快照 ----
    c.put("/api/library/favorites/2001", json=_snap("2001", "有效收藏", COVER_2001))
    _exec(
        db_path,
        "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
        ("brokenfav", "{oops", "2026-12-26"),
    )

    # ---- 播放列表：有效条目 + 孤儿合集条目 + 损坏条目 ----
    playlist = c.post("/api/playlists", json={"name": "有效合集"}).json()
    c.post(f"/api/playlists/{playlist['id']}/items", json=_snap("2001", "有效收藏", COVER_2001))
    _exec(
        db_path,
        "INSERT INTO playlist_items (playlist_id, video_id, snapshot, position, added_at) VALUES (?, ?, ?, ?, ?)",
        (999, "3001", json.dumps(_snap("3001"), ensure_ascii=False), 0, "2026-12-26"),
    )
    _exec(
        db_path,
        "INSERT INTO playlist_items (playlist_id, video_id, snapshot, position, added_at) VALUES (?, ?, ?, ?, ?)",
        (playlist["id"], "bad-snap", "not-json", 1, "2026-12-26"),
    )

    # ---- 图片缓存：一张被引用、一张未被引用 ----
    referenced_file = image_cache / f"{hashlib.sha1(COVER_2001.encode('utf-8')).hexdigest()}.jpg"
    _write(referenced_file, b"cached")
    unused_file = image_cache / "unusedimg.jpg"
    _write(unused_file, b"stale")

    # ---- 体检报告 ----
    report = c.get("/api/maintenance/report").json()
    counts = report["counts"]
    assert report["healthy"] is False
    assert counts["downloads_total"] == 3 and counts["downloads_completed"] == 2
    assert counts["missing_download_records"] == 1
    assert counts["temp_files"] == 2 and counts["temp_bytes"] == 30
    assert counts["orphan_files"] == 2 and counts["orphan_bytes"] == 100
    assert counts["orphan_playlist_items"] == 1
    assert counts["broken_records"] == 2
    assert counts["unused_image_cache"] == 1 and counts["unused_image_bytes"] == 5
    assert counts["image_cache_files"] == 2 and counts["image_cache_bytes"] == 11
    assert counts["download_files"] == 6 and counts["download_dir_bytes"] == 260
    assert report["issue_count"] == 8
    assert report["reclaimable_bytes"] == 135
    assert report["last_cleanup_at"] == ""

    samples = report["samples"]
    assert [item["name"] for item in samples["missing_downloads"]] == ["gone (105003).mp4"]
    assert samples["missing_downloads"][0]["detail"] == "丢失的任务"
    assert [item["name"] for item in samples["temp_files"]] == ["leftover.tmp", "nested/partial.part"]
    assert [item["name"] for item in samples["orphan_files"]] == ["series/random.bin", "untracked.mp4"]
    assert [item["name"] for item in samples["unused_images"]] == ["unusedimg.jpg"]
    assert {item["name"] for item in samples["broken_records"]} == {
        "favorites · brokenfav",
        "playlist_items · 1 · bad-snap",
    }

    # ---- 安全项清理（不含未关联文件）----
    safe_actions = [
        "missing_download_records",
        "temp_files",
        "unused_image_cache",
        "orphan_playlist_items",
        "broken_records",
    ]
    result = c.post("/api/maintenance/cleanup", json={"actions": safe_actions}).json()
    assert result["success"] is True
    assert result["removed"] == {
        "missing_download_records": 1,
        "temp_files": 2,
        "orphan_files": 0,
        "unused_image_cache": 1,
        "orphan_playlist_items": 1,
        "broken_records": 2,
    }
    assert result["freed_bytes"] == 35
    assert result["message"] == (
        "清理完成：失效下载记录 1 条、临时文件 2 个、未关联文件 0 个、"
        "未引用图片缓存 1 个、孤儿合集条目 1 条、损坏记录 2 条，释放 35 B"
    )

    # 已下载文件与正在下载的文件不受影响，未关联文件保留
    assert (download_dir / "good (105001).mp4").exists()
    assert (download_dir / "series" / "active.mp4").exists()
    assert (download_dir / "untracked.mp4").exists()
    assert (download_dir / "series" / "random.bin").exists()
    assert not (download_dir / "leftover.tmp").exists()
    assert not (download_dir / "nested" / "partial.part").exists()
    assert referenced_file.exists()
    assert not unused_file.exists()

    # 数据库记录正确：有效记录保留，损坏 / 孤儿被清
    snapshot = c.get("/api/maintenance/report").json()
    assert snapshot["counts"]["downloads_total"] == 2
    assert snapshot["counts"]["missing_download_records"] == 0
    assert snapshot["counts"]["temp_files"] == 0
    assert snapshot["counts"]["broken_records"] == 0
    assert snapshot["counts"]["orphan_playlist_items"] == 0
    assert snapshot["counts"]["unused_image_cache"] == 0
    assert snapshot["counts"]["orphan_files"] == 2
    assert snapshot["issue_count"] == 2 and snapshot["healthy"] is False
    assert snapshot["last_cleanup_at"]

    favorites = c.get("/api/library/favorites").json()
    assert [item["video_id"] for item in favorites] == ["2001"]
    detail = c.get(f"/api/playlists/{playlist['id']}").json()
    assert [item["video_id"] for item in detail["items"]] == ["2001"]

    # ---- 显式清理未关联文件 ----
    result = c.post("/api/maintenance/cleanup", json={"actions": ["orphan_files"]}).json()
    assert result["removed"]["orphan_files"] == 2
    assert result["freed_bytes"] == 100
    assert "未关联文件 2 个" in result["message"]
    assert not (download_dir / "untracked.mp4").exists()
    assert not (download_dir / "series" / "random.bin").exists()
    assert (download_dir / "series" / "active.mp4").exists()
    # 清空后的 nested 子目录被回收
    assert not (download_dir / "nested").exists()

    final = result["report"]
    assert final["healthy"] is True
    assert final["issue_count"] == 0
    assert final["reclaimable_bytes"] == 0
    assert final["counts"]["download_files"] == 2
    assert final["counts"]["download_dir_bytes"] == 130
    assert final["last_cleanup_at"]

    # ---- 再次清理：幂等，无项目可清 ----
    again = c.post("/api/maintenance/cleanup", json={"actions": ["temp_files", "orphan_files"]}).json()
    assert again["removed"]["temp_files"] == 0 and again["removed"]["orphan_files"] == 0
    assert again["freed_bytes"] == 0
    assert again["message"] == "没有需要清理的项目"
    assert again["report"]["healthy"] is True


def test_cleanup_request_validation(client):
    c, _ = client
    assert c.post("/api/maintenance/cleanup", json={"actions": []}).status_code == 422
    assert c.post("/api/maintenance/cleanup", json={"actions": ["unknown"]}).status_code == 422
    assert c.post("/api/maintenance/cleanup", json={}).status_code == 422
    # 未传 action 以外字段不影响
    ok = c.post("/api/maintenance/cleanup", json={"actions": ["temp_files"]}).json()
    assert ok["message"] == "没有需要清理的项目"


def test_orphan_detection_ignores_referenced_series_files(client):
    """系列子目录内被任务引用的文件不会被当作未关联文件。"""
    c, tmp_path = client
    download_dir = tmp_path / "downloads"
    _write(download_dir / "某种系列" / "第一话 (5001).mp4", b"x" * 12)

    _exec(
        tmp_path / "data" / "app.db",
        "INSERT INTO downloads (video_id, title, filename, status, downloaded, total_size, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, '2026-12-26', '2026-12-26')",
        ("5001", "第一话", "某种系列/第一话 (5001).mp4", "paused", 12, 100),
    )
    report = c.get("/api/maintenance/report").json()
    assert report["counts"]["orphan_files"] == 0
    assert report["counts"]["missing_download_records"] == 0
    assert report["counts"]["download_files"] == 1
    assert report["healthy"] is True


def test_cleanup_preserves_referenced_partial_files(client):
    c, tmp_path = client
    path = tmp_path / "downloads" / "keep.part"
    _write(path, b"partial")
    _exec(tmp_path / "data" / "app.db",
          "INSERT INTO downloads (video_id, filename, status) VALUES ('910', 'keep.part', 'paused')")
    result = c.post("/api/maintenance/cleanup", json={"actions": ["temp_files"]})
    assert result.status_code == 200
    assert path.read_bytes() == b"partial"
