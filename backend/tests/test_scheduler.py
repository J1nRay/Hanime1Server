"""定时计划任务测试：时间计算、CRUD 校验、备份归档轮换、体检/缓存清理与调度循环。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import container
from app.config import Settings
from app.core.errors import AppError
from app.db.database import Database
from app.main import app
from app.schemas.schedule import ScheduledJobCreate, ScheduledJobUpdate
from app.services import scheduler_service as scheduler_module
from app.services.backup_service import BackupService
from app.services.notify_service import Notifier
from app.services.scheduler_service import SchedulerService, compute_next_run
from tests.conftest import WebhookReceiver


@pytest.fixture
def schedule_client(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "access_password", "")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "cf_bypass_url", "")
    monkeypatch.setattr(s, "webhook_enabled", False)
    monkeypatch.setattr(s, "webhook_url", "")
    monkeypatch.setattr(s, "webhook_format", "generic")
    monkeypatch.setattr(
        s, "webhook_events", ["completed", "failed", "all_completed", "schedule_failed"]
    )
    container.video_service.clear_cache()
    with TestClient(app) as test_client:
        yield test_client, tmp_path
    container.video_service.clear_cache()


def _exec(db_path, sql: str, params=()) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------------------------------- 纯函数
def test_compute_next_run():
    tz = timezone(timedelta(hours=8))
    now = datetime(2026, 12, 26, 10, 0, 0, tzinfo=tz)

    # 每日 03:30 已过 → 次日 03:30
    assert compute_next_run("daily", "03:30", 360, now=now) == datetime(2026, 12, 27, 3, 30, tzinfo=tz)
    # 每日 23:00 未到 → 当日 23:00
    assert compute_next_run("daily", "23:00", 360, now=now) == datetime(2026, 12, 26, 23, 0, tzinfo=tz)
    # 正好等于当前时间 → 次日
    assert compute_next_run("daily", "10:00", 360, now=now) == datetime(2026, 12, 27, 10, 0, tzinfo=tz)
    # 固定间隔：从当前时间起算
    assert compute_next_run("interval", "03:30", 90, now=now) == datetime(2026, 12, 26, 11, 30, tzinfo=tz)
    # 非法时间回退到 03:30
    assert compute_next_run("daily", "bad", 360, now=now) == datetime(2026, 12, 27, 3, 30, tzinfo=tz)


# --------------------------------------------------------------------------- CRUD
def test_schedule_crud_and_validation(schedule_client):
    c, _ = schedule_client
    assert c.get("/api/schedules").json() == []
    assert c.get("/api/schedules/backups").json() == []

    created = c.post(
        "/api/schedules",
        json={
            "name": "  每晚备份  ",
            "action": "backup",
            "trigger": "daily",
            "time": "03:30",
            "backup_keep": 5,
            "backup_include_settings": False,
        },
    ).json()
    assert created["id"] >= 1 and created["name"] == "每晚备份"
    assert created["enabled"] is True and created["action"] == "backup"
    assert created["backup_keep"] == 5 and created["backup_include_settings"] is False
    assert created["next_run_at"] and created["last_status"] == "" and created["last_message"] == ""
    next_at = datetime.fromisoformat(created["next_run_at"])
    assert next_at > datetime.now().astimezone()
    assert (next_at.hour, next_at.minute) == (3, 30)

    interval = c.post(
        "/api/schedules",
        json={"name": "", "action": "health_cleanup", "trigger": "interval", "interval_minutes": 45},
    ).json()
    assert interval["name"] == "体检并清理" and interval["interval_minutes"] == 45
    delta = (datetime.fromisoformat(interval["next_run_at"]) - datetime.now().astimezone()).total_seconds()
    assert 44 * 60 <= delta <= 46 * 60

    cache_job = c.post(
        "/api/schedules", json={"action": "cache_cleanup", "trigger": "daily", "time": "04:00"}
    ).json()
    assert cache_job["name"] == "清理缓存" and cache_job["action"] == "cache_cleanup"
    assert len(c.get("/api/schedules").json()) == 3

    # 更新：名称去空白、改时间、停用、保留份数
    updated = c.put(
        f"/api/schedules/{created['id']}",
        json={"name": " 每晚 4 点 ", "time": "04:15", "enabled": False, "backup_keep": 3},
    ).json()
    assert updated["name"] == "每晚 4 点" and updated["time"] == "04:15"
    assert updated["enabled"] is False and updated["backup_keep"] == 3
    assert datetime.fromisoformat(updated["next_run_at"]).hour == 4
    enabled = c.put(f"/api/schedules/{created['id']}", json={"enabled": True}).json()
    assert enabled["enabled"] is True
    assert datetime.fromisoformat(enabled["next_run_at"]) > datetime.now().astimezone()

    # 清空名称回退到动作默认名
    renamed = c.put(f"/api/schedules/{created['id']}", json={"name": "   "}).json()
    assert renamed["name"] == "自动备份"

    # 校验
    assert c.post("/api/schedules", json={"action": "nope"}).status_code == 422
    assert c.post("/api/schedules", json={"trigger": "weekly"}).status_code == 422
    assert c.post("/api/schedules", json={"trigger": "daily", "time": "25:00"}).status_code == 422
    assert c.post("/api/schedules", json={"trigger": "interval", "interval_minutes": 5}).status_code == 422
    assert c.post("/api/schedules", json={"interval_minutes": 20000}).status_code == 422
    assert c.post("/api/schedules", json={"backup_keep": 0}).status_code == 422
    assert c.post("/api/schedules", json={"name": "x" * 41}).status_code == 422

    # 越界
    assert c.put("/api/schedules/999", json={"name": "x"}).status_code == 404
    assert c.delete("/api/schedules/999").status_code == 404
    assert c.post("/api/schedules/999/run").status_code == 404

    assert c.delete(f"/api/schedules/{cache_job['id']}").json()["removed"] is True
    assert len(c.get("/api/schedules").json()) == 2


# --------------------------------------------------------------------------- 立即执行：备份
def test_run_backup_job_archives_and_rotates(schedule_client):
    c, tmp_path = schedule_client
    c.put(
        "/api/library/favorites/2001",
        json={"title": "收藏一", "cover_url": "https://example.com/2001.jpg", "duration": "22:00", "view_count": 100, "like_rate": "95%"},
    )
    c.put("/api/library/watch-later/2002", json={"title": "稍后", "cover_url": "", "duration": ""})
    c.put("/api/library/history/2001", json={"title": "收藏一", "position": 30, "duration": 600, "finished": False})
    playlist = c.post("/api/playlists", json={"name": "备份合集"}).json()
    c.post(f"/api/playlists/{playlist['id']}/items", json={"video_id": "2001", "title": "收藏一"})

    job = c.post(
        "/api/schedules",
        json={
            "name": "测试备份",
            "action": "backup",
            "trigger": "daily",
            "time": "03:30",
            "backup_keep": 2,
            "backup_include_settings": True,
        },
    ).json()
    first = c.post(f"/api/schedules/{job['id']}/run").json()
    assert first["success"] is True
    assert "已生成备份 hanime1server-backup-" in first["message"]
    assert "收藏 1 条" in first["message"] and "稍后观看 1 条" in first["message"]
    assert "观看历史 1 条" in first["message"] and "播放列表 1 个" in first["message"]
    assert "保留最近 2 份" in first["message"] and "清理旧备份" not in first["message"]
    assert first["job"]["last_status"] == "success" and first["job"]["last_run_at"]
    assert first["job"]["last_message"] == first["message"]
    assert datetime.fromisoformat(first["job"]["next_run_at"]) > datetime.now().astimezone()

    archives = c.get("/api/schedules/backups").json()
    assert len(archives) == 1
    name = archives[0]["name"]
    assert archives[0]["size_bytes"] > 0 and archives[0]["created_at"]
    downloaded = c.get(f"/api/schedules/backups/{name}")
    assert downloaded.status_code == 200
    assert "attachment" in downloaded.headers["content-disposition"]
    assert name in downloaded.headers["content-disposition"]
    exported = downloaded.json()
    assert exported["app"] == "Hanime1Server" and exported["version"] == 1
    assert exported["data"]["favorites"][0]["video_id"] == "2001"
    assert "settings" in exported["data"]
    assert (tmp_path / "data" / "backups" / name).exists()
    assert c.get("/api/backup/info").json()["last_export_at"]

    # 连续执行：同秒内也会生成 -1/-2 后缀，保留最近 2 份
    second = c.post(f"/api/schedules/{job['id']}/run").json()
    assert second["success"] is True and "清理旧备份" not in second["message"]
    third = c.post(f"/api/schedules/{job['id']}/run").json()
    assert third["success"] is True and "清理旧备份 1 份" in third["message"]
    archives = c.get("/api/schedules/backups").json()
    assert len(archives) == 2
    from app.services.scheduler_service import _archive_sort_key

    assert [item["name"] for item in archives] == sorted(
        [item["name"] for item in archives], key=_archive_sort_key, reverse=True
    )
    assert third["message"].split("已生成备份 ", 1)[1].split("（", 1)[0] == archives[0]["name"]
    assert len(list((tmp_path / "data" / "backups").glob("*.json"))) == 2

    # 不含设置的备份
    job2 = c.post(
        "/api/schedules",
        json={
            "name": "不带设置",
            "action": "backup",
            "trigger": "interval",
            "interval_minutes": 60,
            "backup_keep": 5,
            "backup_include_settings": False,
        },
    ).json()
    assert c.post(f"/api/schedules/{job2['id']}/run").json()["success"] is True
    archives = c.get("/api/schedules/backups").json()
    assert len(archives) == 3
    newest = c.get(f"/api/schedules/backups/{archives[0]['name']}").json()
    assert "settings" not in newest["data"]

    # 删除归档与文件名校验
    assert c.delete(f"/api/schedules/backups/{archives[0]['name']}").json()["removed"] is True
    assert len(c.get("/api/schedules/backups").json()) == 2
    assert c.get("/api/schedules/backups/not-a-backup.json").status_code == 400
    assert c.delete("/api/schedules/backups/not-a-backup.json").status_code == 400
    assert c.get("/api/schedules/backups/..%2Fapp.db").status_code in (400, 404, 422)
    assert c.get("/api/schedules/backups/hanime1server-backup-20990101-000000.json").status_code == 404


# --------------------------------------------------------------------------- 立即执行：体检与缓存
def test_run_health_and_cache_jobs(schedule_client):
    c, tmp_path = schedule_client
    download_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    db_path = data_dir / "app.db"
    download_dir.mkdir(parents=True, exist_ok=True)
    (download_dir / "leftover.tmp").write_bytes(b"t" * 20)
    _exec(
        db_path,
        "INSERT INTO downloads (video_id, title, filename, status, downloaded, total_size, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, '2026-12-26', '2026-12-26')",
        ("3001", "缺失任务", "gone (3001).mp4", "completed", 10, 10),
    )
    image_cache = data_dir / "cache" / "images"
    image_cache.mkdir(parents=True, exist_ok=True)
    (image_cache / "unused.jpg").write_bytes(b"x" * 10)

    job = c.post(
        "/api/schedules",
        json={"name": "每日体检", "action": "health_cleanup", "trigger": "daily", "time": "04:00"},
    ).json()
    result = c.post(f"/api/schedules/{job['id']}/run").json()
    assert result["success"] is True
    assert result["message"].startswith("清理完成：")
    assert "失效下载记录 1 条" in result["message"]
    assert "临时文件 1 个" in result["message"]
    assert "未引用图片缓存 1 个" in result["message"]
    assert result["job"]["last_status"] == "success"
    assert not (download_dir / "leftover.tmp").exists()
    assert not (image_cache / "unused.jpg").exists()
    report = c.get("/api/maintenance/report").json()
    assert report["healthy"] is True and report["counts"]["downloads_total"] == 0
    assert report["last_cleanup_at"]

    again = c.post(f"/api/schedules/{job['id']}/run").json()
    assert again["success"] is True and again["message"] == "没有需要清理的项目"

    # 缓存清理
    (image_cache / "cover.jpg").write_bytes(b"y" * 30)
    cache_job = c.post(
        "/api/schedules",
        json={"name": "清缓存", "action": "cache_cleanup", "trigger": "interval", "interval_minutes": 60},
    ).json()
    result = c.post(f"/api/schedules/{cache_job['id']}/run").json()
    assert result["success"] is True
    assert result["message"].startswith("已清理 ")
    assert "图片 1 个" in result["message"]
    assert not (image_cache / "cover.jpg").exists()


def test_run_job_failure_is_recorded(schedule_client, monkeypatch):
    c, _ = schedule_client

    async def boom(include_settings: bool = False):
        raise AppError("模拟备份失败")

    monkeypatch.setattr(container.backup_service, "build_export", boom)
    job = c.post(
        "/api/schedules",
        json={"name": "会失败", "action": "backup", "trigger": "daily", "time": "03:30"},
    ).json()
    result = c.post(f"/api/schedules/{job['id']}/run").json()
    assert result["success"] is False
    assert result["message"] == "执行失败：模拟备份失败"
    assert result["job"]["last_status"] == "failed"
    assert result["job"]["last_message"] == "执行失败：模拟备份失败"
    assert datetime.fromisoformat(result["job"]["next_run_at"]) > datetime.now().astimezone()


# --------------------------------------------------------------------------- 调度循环
async def test_scheduler_tick_and_background_loop(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        env_file=tmp_path / ".env",
        frontend_dist=tmp_path / "no_dist",
    )
    settings.ensure_dirs()
    db = Database()
    await db.connect(settings.db_path)
    try:
        await db.execute(
            "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
            ("4001", '{"video_id":"4001","title":"tick"}', "2026-12-26"),
        )
        scheduler = SchedulerService(
            settings, db, backup_service=BackupService(db, settings), tick_seconds=0.05
        )
        job = await scheduler.create_job(
            ScheduledJobCreate(name="tick 测试", action="backup", trigger="interval", interval_minutes=15)
        )
        past = (datetime.now().astimezone() - timedelta(minutes=1)).isoformat(timespec="seconds")
        await db.execute("UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (past, job["id"]))

        # 并发检查同一次到期，只执行一次并推进 next_run
        assert sorted(await asyncio.gather(scheduler.tick(), scheduler.tick())) == [0, 1]
        updated = await scheduler.get_job(job["id"])
        assert updated["last_status"] == "success"
        assert "已生成备份" in updated["last_message"]
        assert datetime.fromisoformat(updated["next_run_at"]) > datetime.now().astimezone()
        assert len(await scheduler.list_archives()) == 1
        # 未到期不会重复执行
        assert await scheduler.tick() == 0

        # next_run 缺失时只补算、不立即执行
        await db.execute("UPDATE scheduled_jobs SET next_run_at = '' WHERE id = ?", (job["id"],))
        assert await scheduler.tick() == 0
        refilled = await scheduler.get_job(job["id"])
        assert refilled["next_run_at"]
        assert datetime.fromisoformat(refilled["next_run_at"]) > datetime.now().astimezone()

        # 停用后不执行
        await scheduler.update_job(job["id"], ScheduledJobUpdate(enabled=False))
        await db.execute("UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (past, job["id"]))
        assert await scheduler.tick() == 0

        # 后台循环：重新启用并设为到期，start 后自动执行
        await scheduler.update_job(job["id"], ScheduledJobUpdate(enabled=True))
        await db.execute("UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (past, job["id"]))
        await scheduler.start()
        try:
            for _ in range(80):
                if len(await scheduler.list_archives()) >= 2:
                    break
                await asyncio.sleep(0.05)
            assert len(await scheduler.list_archives()) >= 2
        finally:
            await scheduler.shutdown()
        final = await scheduler.get_job(job["id"])
        assert final["last_status"] == "success"
        assert json.loads((await scheduler.archive_path((await scheduler.list_archives())[0]["name"])).read_text(encoding="utf-8"))["app"] == "Hanime1Server"
    finally:
        await db.close()


# --------------------------------------------------------------------------- 执行历史
def test_run_history_records_filters_pagination_and_clear(schedule_client, monkeypatch):
    c, _ = schedule_client
    assert c.get("/api/schedules/runs").json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
        "summary": {"total": 0, "success": 0, "failed": 0, "last_failure_at": ""},
    }

    state = {"fail": False}
    original = container.backup_service.build_export

    async def maybe_boom(include_settings: bool = False):
        if state["fail"]:
            raise AppError("模拟备份失败")
        return await original(include_settings=include_settings)

    monkeypatch.setattr(container.backup_service, "build_export", maybe_boom)

    job_a = c.post(
        "/api/schedules", json={"name": "任务 A", "action": "backup", "trigger": "daily", "time": "03:30"}
    ).json()
    for _ in range(2):
        ok = c.post(f"/api/schedules/{job_a['id']}/run").json()
        assert ok["success"] is True
        assert ok["run"]["status"] == "success" and ok["run"]["source"] == "manual"
        assert ok["run"]["alert_sent"] is False and ok["run"]["alert_detail"] == ""
        assert ok["run"]["message"] == ok["message"]
        assert ok["run"]["started_at"] and ok["run"]["finished_at"]
        assert ok["run"]["duration_ms"] >= 0
        assert ok["run"]["job_name"] == "任务 A" and ok["run"]["action"] == "backup"

    state["fail"] = True
    failed = c.post(f"/api/schedules/{job_a['id']}/run").json()
    assert failed["success"] is False
    assert failed["run"]["status"] == "failed"
    assert failed["run"]["message"] == "执行失败：模拟备份失败"
    assert failed["run"]["alert_sent"] is False
    assert failed["run"]["alert_detail"] == "未配置 Webhook 地址"

    job_b = c.post(
        "/api/schedules",
        json={"name": "任务 B", "action": "health_cleanup", "trigger": "interval", "interval_minutes": 60},
    ).json()
    state["fail"] = False
    assert c.post(f"/api/schedules/{job_b['id']}/run").json()["success"] is True

    data = c.get("/api/schedules/runs").json()
    assert data["total"] == 4 and len(data["items"]) == 4
    assert [item["status"] for item in data["items"]] == ["success", "failed", "success", "success"]
    assert [item["job_id"] for item in data["items"]] == [job_b["id"], job_a["id"], job_a["id"], job_a["id"]]
    assert data["summary"]["total"] == 4 and data["summary"]["success"] == 3
    assert data["summary"]["failed"] == 1
    assert data["summary"]["last_failure_at"] == failed["run"]["started_at"]
    assert data["items"][0]["job_name"] == "任务 B" and data["items"][0]["action"] == "health_cleanup"

    only_a = c.get("/api/schedules/runs", params={"job_id": job_a["id"]}).json()
    assert only_a["total"] == 3 and [item["job_id"] for item in only_a["items"]] == [job_a["id"]] * 3
    assert only_a["summary"]["total"] == 4  # 摘要始终为全局统计

    only_failed = c.get("/api/schedules/runs", params={"status": "failed"}).json()
    assert only_failed["total"] == 1 and only_failed["items"][0]["id"] == failed["run"]["id"]
    only_ok_b = c.get(
        "/api/schedules/runs", params={"job_id": job_b["id"], "status": "success"}
    ).json()
    assert only_ok_b["total"] == 1

    page1 = c.get("/api/schedules/runs", params={"limit": 2, "offset": 0}).json()
    page2 = c.get("/api/schedules/runs", params={"limit": 2, "offset": 2}).json()
    assert page1["total"] == 4 and page2["total"] == 4
    assert len(page1["items"]) == 2 and len(page2["items"]) == 2
    assert {item["id"] for item in page1["items"]}.isdisjoint({item["id"] for item in page2["items"]})
    assert c.get("/api/schedules/runs", params={"limit": 2, "offset": 99}).json()["items"] == []

    # 参数校验
    assert c.get("/api/schedules/runs", params={"status": "paused"}).status_code == 422
    assert c.get("/api/schedules/runs", params={"limit": 0}).status_code == 422
    assert c.get("/api/schedules/runs", params={"limit": 101}).status_code == 422
    assert c.get("/api/schedules/runs", params={"offset": -1}).status_code == 422
    assert c.get("/api/schedules/runs", params={"job_id": 0}).status_code == 422

    # 删除任务后历史仍保留（任务名与动作来自执行时快照）
    assert c.delete(f"/api/schedules/{job_a['id']}").json()["removed"] is True
    kept = c.get("/api/schedules/runs", params={"job_id": job_a["id"]}).json()
    assert kept["total"] == 3 and kept["items"][0]["job_name"] == "任务 A"

    # 按任务清空 / 全部清空（幂等）
    assert c.delete("/api/schedules/runs", params={"job_id": job_b["id"]}).json() == {
        "success": True,
        "removed": 1,
    }
    assert c.get("/api/schedules/runs").json()["total"] == 3
    assert c.delete("/api/schedules/runs").json()["removed"] == 3
    assert c.get("/api/schedules/runs").json()["total"] == 0
    assert c.delete("/api/schedules/runs").json()["removed"] == 0


def test_failed_run_sends_schedule_failed_webhook_alert(schedule_client, monkeypatch):
    c, _ = schedule_client
    s = container.settings
    receiver = WebhookReceiver()
    state = {"fail": True}
    original = container.backup_service.build_export

    async def maybe_boom(include_settings: bool = False):
        if state["fail"]:
            raise AppError("磁盘已满")
        return await original(include_settings=include_settings)

    monkeypatch.setattr(container.backup_service, "build_export", maybe_boom)
    try:
        s.webhook_enabled = True
        s.webhook_url = receiver.url
        s.webhook_events = ["schedule_failed"]
        s.webhook_format = "generic"
        job = c.post(
            "/api/schedules", json={"name": "每日备份", "action": "backup", "trigger": "daily", "time": "03:30"}
        ).json()

        first = c.post(f"/api/schedules/{job['id']}/run").json()
        assert first["success"] is False
        assert first["run"]["alert_sent"] is True and first["run"]["alert_detail"] == "HTTP 200"
        assert len(receiver.requests) == 1
        req = receiver.requests[0]
        assert req["headers"].get("x-hanime1-event") == "schedule_failed"
        body = req["body"]
        assert body["event"] == "schedule_failed" and body["title"] == "计划任务失败"
        assert "计划任务「每日备份」（备份）执行失败" in body["message"]
        assert "执行失败：执行失败" not in body["message"]
        assert "磁盘已满" in body["message"] and "连续失败" not in body["message"]
        assert body["job_id"] == job["id"] and body["job_name"] == "每日备份"
        assert body["action"] == "backup" and body["source"] == "manual"
        assert body["run_id"] == first["run"]["id"] and body["consecutive_failures"] == 1
        assert "磁盘已满" in body["error"]

        # 连续失败计数递增
        second = c.post(f"/api/schedules/{job['id']}/run").json()
        assert second["run"]["alert_sent"] is True
        assert len(receiver.requests) == 2
        body2 = receiver.requests[1]["body"]
        assert body2["consecutive_failures"] == 2 and "已连续失败 2 次" in body2["message"]

        # 成功后不发送告警，连续失败计数清零
        state["fail"] = False
        ok = c.post(f"/api/schedules/{job['id']}/run").json()
        assert ok["success"] is True and ok["run"]["alert_sent"] is False
        assert len(receiver.requests) == 2
        state["fail"] = True
        third = c.post(f"/api/schedules/{job['id']}/run").json()
        assert third["run"]["alert_sent"] is True
        assert receiver.requests[2]["body"]["consecutive_failures"] == 1

        # 未订阅事件 → 记录未告警原因
        s.webhook_events = ["completed"]
        skipped = c.post(f"/api/schedules/{job['id']}/run").json()
        assert skipped["run"]["alert_sent"] is False and skipped["run"]["alert_detail"] == "未订阅该事件"
        assert len(receiver.requests) == 3

        # 关闭总开关 → 记录未告警原因
        s.webhook_events = ["schedule_failed"]
        s.webhook_enabled = False
        disabled = c.post(f"/api/schedules/{job['id']}/run").json()
        assert disabled["run"]["alert_sent"] is False and disabled["run"]["alert_detail"] == "Webhook 未启用"
        assert len(receiver.requests) == 3

        # 机器人格式沿用既有转换
        s.webhook_enabled = True
        s.webhook_format = "dingtalk"
        c.post(f"/api/schedules/{job['id']}/run")
        assert len(receiver.requests) == 4
        ding = receiver.requests[3]["body"]
        assert ding["msgtype"] == "text" and "计划任务「每日备份」" in ding["text"]["content"]
        assert receiver.requests[3]["headers"].get("x-hanime1-event") == "schedule_failed"

        # 告警地址不可达：任务仍记录失败，告警结果标记未发送
        s.webhook_format = "generic"
        s.webhook_url = "http://127.0.0.1:1/hook"
        unreachable = c.post(f"/api/schedules/{job['id']}/run").json()
        assert unreachable["success"] is False
        assert unreachable["run"]["alert_sent"] is False
        assert unreachable["run"]["alert_detail"].startswith("Webhook 请求失败")

        runs = c.get("/api/schedules/runs", params={"status": "failed"}).json()
        assert runs["total"] == 7 and runs["summary"]["failed"] == 7
        assert runs["items"][0]["alert_detail"].startswith("Webhook 请求失败")
    finally:
        receiver.close()


def test_webhook_events_supports_schedule_failed(schedule_client):
    c, tmp_path = schedule_client
    bad = c.put("/api/settings", json={"webhook_events": ["schedule_failed", "unknown"]})
    assert bad.status_code == 422
    resp = c.put(
        "/api/settings",
        json={
            "webhook_url": "http://127.0.0.1:9999/hook",
            "webhook_enabled": True,
            "webhook_events": ["schedule_failed", "schedule_failed"],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["settings"]["webhook_events"] == ["schedule_failed"]
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "WEBHOOK_EVENTS=schedule_failed" in env_text
    saved = c.get("/api/settings").json()
    assert saved["webhook_events"] == ["schedule_failed"] and saved["webhook_enabled"] is True


def test_run_history_retention_limit(schedule_client, monkeypatch):
    c, _ = schedule_client
    monkeypatch.setattr(scheduler_module, "MAX_RUN_HISTORY", 3)
    job = c.post(
        "/api/schedules",
        json={"name": "清理缓存", "action": "cache_cleanup", "trigger": "interval", "interval_minutes": 300},
    ).json()
    run_ids = []
    for _ in range(5):
        res = c.post(f"/api/schedules/{job['id']}/run").json()
        assert res["success"] is True
        run_ids.append(res["run"]["id"])
    data = c.get("/api/schedules/runs").json()
    assert data["total"] == 3 and data["summary"]["total"] == 3
    assert [item["id"] for item in data["items"]] == list(reversed(run_ids[-3:]))


async def test_schedule_tick_records_schedule_source(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        env_file=tmp_path / ".env",
        frontend_dist=tmp_path / "no_dist",
    )
    settings.ensure_dirs()
    db = Database()
    await db.connect(settings.db_path)
    try:
        scheduler = SchedulerService(
            settings, db, backup_service=BackupService(db, settings), tick_seconds=0.05
        )
        job = await scheduler.create_job(
            ScheduledJobCreate(name="定时来源", action="backup", trigger="interval", interval_minutes=15)
        )
        past = (datetime.now().astimezone() - timedelta(minutes=1)).isoformat(timespec="seconds")
        await db.execute("UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (past, job["id"]))
        assert await scheduler.tick() == 1
        data = await scheduler.list_runs(job_id=job["id"])
        assert data["total"] == 1
        run = data["items"][0]
        assert run["source"] == "schedule" and run["status"] == "success"
        assert run["job_name"] == "定时来源" and run["action"] == "backup"
        assert run["alert_sent"] is False and run["duration_ms"] >= 0
        assert run["message"].startswith("已生成备份")
        assert data["summary"]["last_failure_at"] == ""
    finally:
        await db.close()


def test_backup_failure_when_backups_path_is_blocked(schedule_client):
    """真实失败路径：data/backups 被同名文件占用时，任务记为失败、归档列表仍可访问。"""
    c, tmp_path = schedule_client
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "backups").write_text("blocked", encoding="utf-8")
    assert c.get("/api/schedules/backups").json() == []
    job = c.post(
        "/api/schedules", json={"name": "被阻塞的备份", "action": "backup", "trigger": "daily", "time": "03:30"}
    ).json()
    res = c.post(f"/api/schedules/{job['id']}/run").json()
    assert res["success"] is False and res["message"].startswith("执行失败：")
    assert res["run"]["status"] == "failed" and res["run"]["alert_sent"] is False
    assert res["run"]["alert_detail"] == "未配置 Webhook 地址"
    assert c.get("/api/schedules/backups").json() == []
    assert c.delete(f"/api/schedules/{job['id']}").json()["removed"] is True


def test_filesystem_failure_message_hides_absolute_path(schedule_client):
    c, tmp_path = schedule_client
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "backups").write_text("blocked", encoding="utf-8")
    job = c.post(
        "/api/schedules", json={"name": "路径隐藏", "action": "backup", "trigger": "daily", "time": "03:30"}
    ).json()
    res = c.post(f"/api/schedules/{job['id']}/run").json()
    assert res["success"] is False and res["message"].startswith("执行失败：")
    assert str(tmp_path) not in res["message"] and "WinError" not in res["message"]
    assert len(res["message"]) < 160
