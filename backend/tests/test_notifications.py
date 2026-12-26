"""通知与收尾动作测试：Webhook 推送 / 格式 / 事件过滤、全部完成检测与自动关机/休眠倒计时取消。"""

from __future__ import annotations

import asyncio

import pytest

from app.config import Settings
from app.core.power import build_power_command, execute_power_action
from app.db.database import Database
from app.services import download_service as ds_module
from app.services.download_service import DownloadManager
from app.services.notify_service import Notifier
from tests.conftest import WebhookReceiver
from tests.test_download import FakeVideoService, RangeServer, make_detail, make_payload, wait_until


@pytest.fixture
async def env(tmp_path, monkeypatch):
    # 兜底：即使测试误触发也绝不真正关机 / 休眠
    monkeypatch.setenv("POWER_ACTION_DRY_RUN", "true")
    monkeypatch.setattr(ds_module, "MULTI_SEGMENT_MIN_SIZE", 64 * 1024)
    settings = Settings(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        env_file=tmp_path / ".env",
        fetch_mode="direct",
        max_concurrent_downloads=2,
        download_segments=4,
        auto_group_by_series=False,
    )
    settings.ensure_dirs()
    db = Database()
    await db.connect(settings.db_path)
    videos = FakeVideoService()
    receiver = WebhookReceiver()
    notifier = Notifier(settings)
    executed: list[str] = []
    manager = DownloadManager(
        settings, videos, db, notifier=notifier, power_executor=executed.append  # type: ignore[arg-type]
    )
    await manager.init()
    try:
        yield manager, videos, settings, db, receiver, executed, notifier
    finally:
        await manager.shutdown()
        await db.close()
        receiver.close()


async def test_webhook_receives_completed_failed_and_all_completed(env):
    manager, videos, settings, db, receiver, executed, notifier = env
    payload = make_payload(128 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        settings.webhook_enabled = True
        settings.webhook_url = receiver.url
        settings.webhook_events = ["completed", "failed", "all_completed"]

        videos.details["5101"] = make_detail("5101", server.url, title="通知测试 第一话")
        await manager.start("5101")
        assert await wait_until(lambda: manager.get("5101").status == "completed", timeout=15)
        assert await wait_until(lambda: len(receiver.requests) >= 2, timeout=5), receiver.requests

        bodies = [item["body"] for item in receiver.requests]
        assert [body["event"] for body in bodies] == ["completed", "all_completed"]
        completed, all_done = bodies
        assert completed["title"] == "下载完成"
        assert completed["video_id"] == "5101"
        assert "通知测试 第一话" in completed["message"]
        assert completed["quality"] == "1080p"
        assert completed["size_bytes"] == len(payload)
        assert completed["app"] == "Hanime1Server" and completed["timestamp"]
        assert all_done["title"] == "全部下载完成"
        assert all_done["count"] == 1
        assert "1 个下载任务" in all_done["message"]
        assert all_done["post_action"] == "none" and all_done["delay_seconds"] == 0
        assert receiver.requests[0]["headers"].get("x-hanime1-event") == "completed"
        assert receiver.requests[1]["headers"].get("x-hanime1-event") == "all_completed"
        assert executed == [], "未开启收尾动作时不应执行任何系统命令"

        # 失败任务发 failed 通知；存在失败任务时不应触发 all_completed
        videos.details["5102"] = make_detail("5102", server.fail_url, title="注定失败的通知")
        await manager.start("5102")
        assert await wait_until(lambda: manager.get("5102").status == "failed", timeout=10)
        assert await wait_until(lambda: len(receiver.requests) >= 3, timeout=5)
        await asyncio.sleep(0.3)
        events = [item["body"]["event"] for item in receiver.requests]
        assert events == ["completed", "all_completed", "failed"], events
        failed = receiver.requests[-1]["body"]
        assert failed["title"] == "下载失败"
        assert "注定失败的通知" in failed["message"] and "404" in failed["message"]
    finally:
        server.close()


async def test_webhook_event_filter_and_toggle(env):
    manager, videos, settings, db, receiver, executed, notifier = env
    payload = make_payload(96 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        settings.webhook_enabled = True
        settings.webhook_url = receiver.url
        settings.webhook_events = ["failed"]

        videos.details["5201"] = make_detail("5201", server.url, title="过滤测试一")
        await manager.start("5201")
        assert await wait_until(lambda: manager.get("5201").status == "completed", timeout=15)
        await asyncio.sleep(0.35)
        assert receiver.requests == [], "未订阅 completed 时不应推送"

        videos.details["5202"] = make_detail("5202", server.fail_url, title="过滤测试二")
        await manager.start("5202")
        assert await wait_until(lambda: manager.get("5202").status == "failed", timeout=10)
        assert await wait_until(lambda: len(receiver.requests) == 1, timeout=5)
        assert receiver.requests[0]["body"]["event"] == "failed"

        # 关闭总开关：不再发送任何事件
        settings.webhook_enabled = False
        settings.webhook_events = ["completed", "failed", "all_completed"]
        videos.details["5203"] = make_detail("5203", server.url, title="关闭测试")
        await manager.start("5203")
        assert await wait_until(lambda: manager.get("5203").status == "completed", timeout=15)
        await asyncio.sleep(0.35)
        assert len(receiver.requests) == 1

        # send_event 未启用 / 未订阅时的返回信息
        settings.webhook_url = receiver.url
        settings.webhook_events = []
        ok, _, message = await notifier.send_event("completed", "t", "m")
        assert ok is False and "未启用" in message
        settings.webhook_enabled = True
        ok, _, message = await notifier.send_event("completed", "t", "m")
        assert ok is False and "未订阅" in message
    finally:
        server.close()


async def test_webhook_formats_and_test_send(env):
    manager, videos, settings, db, receiver, executed, notifier = env
    settings.webhook_url = receiver.url
    for fmt in ("dingtalk", "wecom", "feishu", "generic"):
        settings.webhook_format = fmt
        before = len(receiver.requests)
        ok, latency, message = await notifier.test(url=receiver.url)
        assert ok and "测试通知已发送" in message and latency >= 0
        assert await wait_until(lambda: len(receiver.requests) == before + 1, timeout=3)
        body = receiver.requests[-1]["body"]
        if fmt in ("dingtalk", "wecom"):
            assert body["msgtype"] == "text" and "测试通知" in body["text"]["content"]
        elif fmt == "feishu":
            assert body["msg_type"] == "text" and "测试通知" in body["content"]["text"]
        else:
            assert body["event"] == "test" and body["title"] == "Hanime1Server 测试通知"
            assert body["source"] == "settings"

    # 非 2xx 响应按失败返回
    receiver.status = 500
    ok, _, message = await notifier.test(url=receiver.url)
    assert ok is False and "HTTP 500" in message
    receiver.status = 200

    # 未配置地址
    settings.webhook_url = ""
    ok, _, message = await notifier.test()
    assert ok is False and "未配置 Webhook 地址" in message


async def test_all_completed_triggers_power_action(env):
    manager, videos, settings, db, receiver, executed, notifier = env
    payload = make_payload(64 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        settings.webhook_enabled = False
        settings.post_download_action = "shutdown"
        settings.post_download_delay_seconds = 0
        videos.details["5301"] = make_detail("5301", server.url, title="关机测试")
        await manager.start("5301")
        assert await wait_until(lambda: manager.get("5301").status == "completed", timeout=15)
        assert await wait_until(lambda: executed == ["shutdown"], timeout=5), (executed, manager.power_status())
        status = manager.power_status()
        assert status["pending"] is False
        assert status["action"] == "shutdown" and status["delay_seconds"] == 0
        # 只触发一次：再次检查不会重复执行
        await manager._check_all_done()
        await asyncio.sleep(0.1)
        assert executed == ["shutdown"]
    finally:
        server.close()


async def test_power_action_countdown_notifies_and_can_be_cancelled(env):
    manager, videos, settings, db, receiver, executed, notifier = env
    payload = make_payload(64 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        settings.webhook_enabled = True
        settings.webhook_url = receiver.url
        settings.post_download_action = "sleep"
        settings.post_download_delay_seconds = 30
        videos.details["5401"] = make_detail("5401", server.url, title="休眠取消测试")
        await manager.start("5401")
        assert await wait_until(lambda: manager.get("5401").status == "completed", timeout=15)
        assert await wait_until(lambda: manager.power_status()["pending"] is True, timeout=5)
        status = manager.power_status()
        assert status["pending_action"] == "sleep"
        assert status["deadline"]
        assert 0 < status["remaining_seconds"] <= 30

        # all_completed 的 Webhook 载荷带上收尾动作与延迟
        assert await wait_until(lambda: len(receiver.requests) >= 2, timeout=5)
        all_done = receiver.requests[-1]["body"]
        assert all_done["event"] == "all_completed"
        assert all_done["post_action"] == "sleep" and all_done["delay_seconds"] == 30

        # 修改收尾配置会取消待执行倒计时（避免按旧配置关机）
        settings.post_download_action = "none"
        manager.on_settings_changed()
        assert await wait_until(lambda: manager.power_status()["pending"] is False, timeout=5)
        assert executed == []

        # 再次触发并测试手动取消
        settings.post_download_action = "sleep"
        settings.post_download_delay_seconds = 20
        videos.details["5402"] = make_detail("5402", server.url, title="再次触发")
        await manager.start("5402")
        assert await wait_until(lambda: manager.get("5402").status == "completed", timeout=15)
        assert await wait_until(lambda: manager.power_status()["pending"] is True, timeout=5)
        ok, message = await manager.cancel_power_action()
        assert ok is True and message == "已取消自动休眠"
        assert manager.power_status()["pending"] is False
        await asyncio.sleep(0.2)
        assert executed == []
        ok2, message2 = await manager.cancel_power_action()
        assert ok2 is False and "没有待执行" in message2
    finally:
        server.close()


def test_power_command_build_and_dry_run(monkeypatch):
    assert build_power_command("shutdown", "win32") == ["shutdown", "/s", "/t", "0"]
    assert build_power_command("sleep", "win32")[0] == "rundll32.exe"
    assert build_power_command("shutdown", "linux") == ["systemctl", "poweroff"]
    assert build_power_command("sleep", "linux") == ["systemctl", "suspend"]
    assert build_power_command("shutdown", "darwin")[0] == "osascript"
    assert build_power_command("sleep", "darwin") == ["pmset", "sleepnow"]
    with pytest.raises(ValueError):
        build_power_command("explode", "linux")

    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))

    monkeypatch.setattr("app.core.power.subprocess.run", fake_run)
    monkeypatch.setenv("POWER_ACTION_DRY_RUN", "true")
    execute_power_action("shutdown")
    assert calls == [], "试运行模式不应真正执行命令"

    monkeypatch.setenv("POWER_ACTION_DRY_RUN", "false")
    execute_power_action("shutdown")
    assert calls == [build_power_command("shutdown")]


async def test_new_download_cancels_pending_power_action(env):
    manager, _, settings, _, _, executed, _ = env
    settings.post_download_action = "sleep"
    manager._start_power_countdown("sleep", 30)
    await manager.start("new")
    assert not manager.power_status()["pending"]
    assert executed == []
