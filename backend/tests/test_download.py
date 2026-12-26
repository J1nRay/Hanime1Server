"""下载管理器测试：使用本机 Range 服务器模拟视频源，验证分段、续传、暂停、限速与失败重试。"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.config import Settings
from app.core.errors import AppError, UpstreamError
from app.schemas.download import DownloadRecord, SegmentModel
from app.db.database import Database
from app.schemas.video import VideoDetail, VideoStream
from app.services import download_service as ds_module
from app.services.download_service import DownloadManager


class RangeServer:
    """支持 Range 的最小 HTTP 服务器，可配置慢速输出、是否忽略 Range 等。"""

    def __init__(
        self,
        payload: bytes,
        *,
        delay: float = 0.0,
        chunk: int = 64 * 1024,
        support_range: bool = True,
        drop_once_on_stream: bool = False,
    ) -> None:
        self.payload = payload
        self.delay = delay
        self.chunk = chunk
        self.support_range = support_range
        self.drop_once_on_stream = drop_once_on_stream
        self.dropped = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # noqa: D401 - 静默
                return

            def do_GET(self):  # noqa: N802
                if self.path.startswith("/fail"):
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return

                data = outer.payload
                range_header = self.headers.get("Range")
                start, end = 0, len(data) - 1
                status = 200
                if outer.support_range and range_header:
                    match = re.match(r"bytes=(\d*)-(\d*)", range_header)
                    if match:
                        if match.group(1):
                            start = int(match.group(1))
                            end = int(match.group(2)) if match.group(2) else len(data) - 1
                        else:
                            length = int(match.group(2) or 0)
                            start = max(len(data) - length, 0)
                        end = min(end, len(data) - 1)
                        if start > end or start >= len(data):
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{len(data)}")
                            self.send_header("Content-Length", "0")
                            self.send_header("Connection", "close")
                            self.end_headers()
                            return
                        status = 206

                body = data[start : end + 1]
                self.send_response(status)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()

                # 模拟传输中途断线：仅对第一次"完整流"请求返回一半数据后直接断开
                if outer.drop_once_on_stream and not outer.dropped and range_header is None:
                    outer.dropped = True
                    try:
                        self.wfile.write(body[: len(body) // 2])
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                    self.close_connection = True
                    return

                try:
                    for offset in range(0, len(body), outer.chunk):
                        self.wfile.write(body[offset : offset + outer.chunk])
                        self.wfile.flush()
                        if outer.delay:
                            time.sleep(outer.delay)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/video.mp4"

    @property
    def fail_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/fail"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class FakeVideoService:
    """按 video_id 返回预置详情；可让指定视频首次解析失败以测试重试。"""

    def __init__(self) -> None:
        self.details: dict[str, VideoDetail] = {}
        self.fail_once: set[str] = set()

    async def get_detail(self, video_id: str) -> VideoDetail:
        if video_id in self.fail_once:
            self.fail_once.discard(video_id)
            raise UpstreamError("模拟的临时解析失败")
        return self.details[video_id]


def make_detail(video_id: str, url: str, title: str = "测试视频", series_title: str = "") -> VideoDetail:
    return VideoDetail(
        video_id=video_id,
        title=title,
        cover_url="https://vdownload.hembed.com/cover.jpg",
        series_title=series_title,
        streams=[VideoStream(quality="1080p", url=url, play_url=url)],
        default_quality="1080p",
    )


def make_payload(size: int) -> bytes:
    return bytes((i * 31 + 7) % 256 for i in range(size))


async def wait_until(predicate, timeout: float = 15.0, interval: float = 0.05) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


@pytest.fixture
async def env(tmp_path, monkeypatch):
    monkeypatch.setattr(ds_module, "MULTI_SEGMENT_MIN_SIZE", 64 * 1024)
    settings = Settings(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        env_file=tmp_path / ".env",
        fetch_mode="direct",
        max_concurrent_downloads=2,
        download_segments=4,
        auto_group_by_series=True,
    )
    settings.ensure_dirs()
    db = Database()
    await db.connect(settings.db_path)
    video_service = FakeVideoService()
    manager = DownloadManager(settings, video_service, db)  # type: ignore[arg-type]
    await manager.init()
    try:
        yield manager, video_service, settings, db
    finally:
        await manager.shutdown()
        await db.close()


async def test_segmented_download_success(env):
    manager, videos, settings, db = env
    payload = make_payload(600 * 1024)
    server = RangeServer(payload, chunk=16 * 1024)
    try:
        videos.details["3001"] = make_detail("3001", server.url, title="分段测试 第一话", series_title="测试系列")
        record = await manager.start("3001")
        assert record.status in ("queued", "downloading")

        assert await wait_until(lambda: manager.get("3001").status == "completed"), manager.get("3001")
        record = manager.get("3001")
        assert record.total_size == len(payload)
        assert record.downloaded == len(payload)
        assert record.error == ""
        assert len(record.segments) == 4
        assert all(seg.downloaded == seg.end - seg.start + 1 for seg in record.segments)
        assert record.filename.startswith("测试系列/")
        assert record.filename.endswith(".mp4")

        path = manager.file_path("3001")
        assert path is not None and path.exists()
        assert path.read_bytes() == payload

        row = await db.fetchone("SELECT status, downloaded FROM downloads WHERE video_id = ?", ("3001",))
        assert row["status"] == "completed"
        assert row["downloaded"] == len(payload)
    finally:
        server.close()


async def test_single_stream_when_range_unsupported(env):
    manager, videos, settings, db = env
    payload = make_payload(300 * 1024)
    server = RangeServer(payload, support_range=False, chunk=32 * 1024)
    try:
        videos.details["3002"] = make_detail("3002", server.url, title="不支持 Range 的视频")
        await manager.start("3002")
        assert await wait_until(lambda: manager.get("3002").status == "completed"), manager.get("3002")
        record = manager.get("3002")
        assert record.total_size == len(payload)
        assert record.downloaded == len(payload)
        assert not record.filename.startswith("测试系列")
        assert (settings.download_dir / record.filename).read_bytes() == payload
    finally:
        server.close()


async def test_pause_and_resume_keeps_integrity(env):
    manager, videos, settings, db = env
    payload = make_payload(2 * 1024 * 1024)
    server = RangeServer(payload, delay=0.03, chunk=8 * 1024)
    try:
        videos.details["3003"] = make_detail("3003", server.url, title="暂停恢复测试")
        await manager.start("3003")
        assert await wait_until(lambda: manager.get("3003").downloaded > 150 * 1024, timeout=10)

        ok, message = await manager.pause("3003")
        assert ok, message
        assert await wait_until(lambda: manager.get("3003").status == "paused", timeout=5)
        paused = manager.get("3003")
        assert 0 < paused.downloaded < len(payload)
        saved = paused.downloaded

        await asyncio.sleep(0.4)
        assert manager.get("3003").downloaded == saved, "暂停后不应继续下载"

        ok, message = await manager.resume("3003")
        assert ok, message
        assert await wait_until(lambda: manager.get("3003").status == "completed", timeout=20), manager.get("3003")
        record = manager.get("3003")
        assert record.downloaded == len(payload) == record.total_size
        path = manager.file_path("3003")
        assert path.read_bytes() == payload, "断点续传后的文件内容必须与源文件完全一致"
    finally:
        server.close()


async def test_failed_download_and_delete(env):
    manager, videos, settings, db = env
    payload = make_payload(128 * 1024)
    server = RangeServer(payload)
    try:
        videos.details["3004"] = make_detail("3004", server.fail_url, title="注定失败")
        await manager.start("3004")
        assert await wait_until(lambda: manager.get("3004").status == "failed", timeout=10)
        record = manager.get("3004")
        assert "404" in record.error

        ok, _ = await manager.delete("3004")
        assert ok is True
        assert manager.get("3004") is None
        assert await db.fetchone("SELECT * FROM downloads WHERE video_id = ?", ("3004",)) is None

        # 删除不存在的任务
        ok, message = await manager.delete("3004")
        assert ok is False and message
    finally:
        server.close()


async def test_retry_after_transient_failure(env):
    manager, videos, settings, db = env
    payload = make_payload(200 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        videos.details["3005"] = make_detail("3005", server.url, title="重试测试")
        videos.fail_once.add("3005")
        await manager.start("3005")
        assert await wait_until(lambda: manager.get("3005").status == "failed", timeout=10)
        record = manager.get("3005")
        assert "临时解析失败" in record.error

        ok, _ = await manager.do_action("3005", "retry")
        assert ok
        assert await wait_until(lambda: manager.get("3005").status == "completed", timeout=15), manager.get("3005")
        record = manager.get("3005")
        assert record.retries == 1
        assert manager.file_path("3005").read_bytes() == payload
    finally:
        server.close()


async def test_concurrency_limit_and_queue(env):
    manager, videos, settings, db = env
    settings.max_concurrent_downloads = 1
    payload = make_payload(512 * 1024)
    server = RangeServer(payload, delay=0.03, chunk=8 * 1024)
    try:
        videos.details["3101"] = make_detail("3101", server.url, title="并发测试一")
        videos.details["3102"] = make_detail("3102", server.url, title="并发测试二")
        await manager.start("3101")
        await manager.start("3102")

        # 任意时刻最多只有一个任务在下载，另一个应处于排队状态
        max_downloading = 0
        for _ in range(10):
            downloading = [r for r in manager._records.values() if r.status == "downloading"]
            max_downloading = max(max_downloading, len(downloading))
            await asyncio.sleep(0.05)
        assert max_downloading <= 1
        statuses = {manager.get("3101").status, manager.get("3102").status}
        assert "queued" in statuses or "downloading" in statuses

        assert await wait_until(
            lambda: manager.get("3101").status == "completed" and manager.get("3102").status == "completed",
            timeout=25,
        ), [manager.get("3101").status, manager.get("3102").status]
        assert manager.file_path("3101").read_bytes() == payload
        assert manager.file_path("3102").read_bytes() == payload

        # 已完成任务重复启动直接返回，不重复下载
        again = await manager.start("3101")
        assert again.status == "completed"
    finally:
        server.close()


async def test_single_download_auto_retry_after_connection_drop(env):
    """单连接（不支持 Range）下载中途断线时，应自动从已写入位置重试续传并完成。"""
    manager, videos, settings, db = env
    payload = make_payload(400 * 1024)
    server = RangeServer(payload, chunk=32 * 1024, support_range=False, drop_once_on_stream=True)
    try:
        videos.details["3305"] = make_detail("3305", server.url, title="断线自动重试测试")
        await manager.start("3305")
        assert await wait_until(lambda: manager.get("3305").status == "completed", timeout=20), manager.get("3305")
        assert server.dropped is True, "测试服务器应至少断线一次"
        record = manager.get("3305")
        assert record.retries == 0  # 任务级重试次数不变，重试发生在单连接下载内部
        assert record.downloaded == len(payload) == record.total_size
        assert manager.file_path("3305").read_bytes() == payload
    finally:
        server.close()


async def test_start_many_and_batch_actions(env):
    manager, videos, settings, db = env
    settings.max_concurrent_downloads = 1
    payload = make_payload(420 * 1024)
    server = RangeServer(payload, delay=0.02, chunk=16 * 1024)
    try:
        for vid in ("3401", "3402", "3403"):
            videos.details[vid] = make_detail(vid, server.url, title=f"批量任务 {vid}")

        # 批量创建：自动去重
        records = await manager.start_many(["3401", "3401", "3402", "3403", "  ", "3401"], quality="1080p")
        assert [r.video_id for r in records] == ["3401", "3402", "3403"]

        # 全部暂停
        affected, message = await manager.batch("pause_all")
        assert affected >= 1 and "暂停" in message
        assert await wait_until(
            lambda: all(manager.get(v).status == "paused" for v in ("3401", "3402", "3403")), timeout=10
        ), [manager.get(v).status for v in ("3401", "3402", "3403")]

        # 暂停后全部继续
        affected, message = await manager.batch("resume_all")
        assert affected == 3 and "继续" in message
        assert await wait_until(
            lambda: all(manager.get(v).status == "completed" for v in ("3401", "3402", "3403")), timeout=30
        ), [manager.get(v).status for v in ("3401", "3402", "3403")]
        for vid in ("3401", "3402", "3403"):
            assert manager.file_path(vid).read_bytes() == payload

        # 再次继续：没有暂停任务
        affected, _ = await manager.batch("resume_all")
        assert affected == 0
        affected, _ = await manager.batch("pause_all")
        assert affected == 0

        # 清理已完成：删除任务、数据库记录与本地文件
        affected, message = await manager.batch("clear_completed")
        assert affected == 3 and "清理" in message
        for vid in ("3401", "3402", "3403"):
            assert manager.get(vid) is None
            assert await db.fetchone("SELECT * FROM downloads WHERE video_id = ?", (vid,)) is None
        assert list((settings.download_dir).rglob("*.mp4")) == []
    finally:
        server.close()


async def test_priority_queue_order(env):
    """高优先级任务应先于普通/低优先级被调度；优先级边界与持久化正确。"""
    manager, videos, settings, db = env
    settings.max_concurrent_downloads = 1
    payload = make_payload(460 * 1024)
    server = RangeServer(payload, delay=0.04, chunk=8 * 1024)
    try:
        for vid in ("3501", "3502", "3503"):
            videos.details[vid] = make_detail(vid, server.url, title=f"优先级任务 {vid}")

        # 3501 先占满唯一并发位；3502 / 3503 进入排队
        await manager.start("3501")
        assert await wait_until(lambda: manager.get("3501").status == "downloading", timeout=5)
        await manager.start("3502")
        await manager.start("3503")
        assert manager.get("3502").status == "queued" and manager.get("3503").status == "queued"

        # 3503 提升为高优先级，3502 降为低优先级
        ok, message = await manager.do_action("3503", "priority_up")
        assert ok and "高" in message
        ok, message = await manager.do_action("3502", "priority_down")
        assert ok and "低" in message
        assert manager.get("3503").priority == 1
        assert manager.get("3502").priority == -1

        # 边界与非法目标
        ok, message = await manager.do_action("3503", "priority_up")
        assert not ok and "最高" in message
        ok, message = await manager.do_action("3502", "priority_down")
        assert not ok and "最低" in message
        ok, _ = await manager.do_action("3501", "priority_up")
        assert not ok, "正在下载的任务不应允许调整优先级"
        ok, _ = await manager.do_action("nope", "priority_up")
        assert not ok

        # 记录完成顺序：3503（高）应先于 3502（低）
        completion_order: list[str] = []
        seen: set[str] = set()
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and len(completion_order) < 3:
            for vid in ("3501", "3502", "3503"):
                record = manager.get(vid)
                if record and record.status == "completed" and vid not in seen:
                    seen.add(vid)
                    completion_order.append(vid)
            await asyncio.sleep(0.02)
        assert completion_order == ["3501", "3503", "3502"], completion_order

        # 优先级已持久化（重启后仍生效）
        row = await db.fetchone("SELECT priority FROM downloads WHERE video_id = '3503'")
        assert row["priority"] == 1

        # 调整优先级会写回数据库并广播记录；已完成任务不可调整
        ok, _ = await manager.do_action("3503", "priority_down")
        assert not ok, "已完成任务不应允许调整优先级"
    finally:
        server.close()


async def test_queue_reorder_changes_schedule_order(env):
    """拖动/手动重排队列后，同优先级任务按新的 queue_order 依次调度，并持久化。"""
    manager, videos, settings, db = env
    settings.max_concurrent_downloads = 1
    payload = make_payload(380 * 1024)
    server = RangeServer(payload, delay=0.04, chunk=8 * 1024)
    try:
        for vid in ("3601", "3602", "3603", "3604"):
            videos.details[vid] = make_detail(vid, server.url, title=f"队列排序 {vid}")

        await manager.start("3601")
        assert await wait_until(lambda: manager.get("3601").status == "downloading", timeout=5)
        for vid in ("3602", "3603", "3604"):
            await manager.start(vid)
        assert all(manager.get(v).status == "queued" for v in ("3602", "3603", "3604"))

        ok, message = await manager.reorder(["3604", "3602", "3603"])
        assert ok and "队列顺序" in message
        assert [r.video_id for r in manager._movable_records()] == ["3604", "3602", "3603"]

        # 非法目标：正在下载 / 不存在 / 空列表
        ok, _ = await manager.reorder(["3601"])
        assert not ok
        ok, _ = await manager.reorder(["nope"])
        assert not ok
        ok, _ = await manager.reorder([])
        assert not ok
        assert [r.video_id for r in manager._movable_records()] == ["3604", "3602", "3603"]

        # 队列顺序已写回数据库
        row = await db.fetchone("SELECT queue_order FROM downloads WHERE video_id = '3604'")
        assert row["queue_order"] == 1
        row = await db.fetchone("SELECT queue_order FROM downloads WHERE video_id = '3602'")
        assert row["queue_order"] == 2

        completion_order: list[str] = []
        seen: set[str] = set()
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and len(completion_order) < 4:
            for vid in ("3601", "3604", "3602", "3603"):
                record = manager.get(vid)
                if record and record.status == "completed" and vid not in seen:
                    seen.add(vid)
                    completion_order.append(vid)
            await asyncio.sleep(0.02)
        assert completion_order == ["3601", "3604", "3602", "3603"], completion_order
    finally:
        server.close()


async def test_speed_schedule_effective_limit(env):
    """时段限速：按传入时间计算生效限速，并在下载限速中真正生效；未命中回退基础限速。"""
    from datetime import datetime

    manager, videos, settings, db = env
    windows = [
        {"start": "22:00", "end": "08:00", "limit_kb": 96},
        {"start": "08:00", "end": "22:00", "limit_kb": 256},
    ]
    settings.speed_schedule = windows
    settings.download_speed_limit_kb = 1024
    settings.speed_schedule_enabled = False
    assert manager.effective_speed_limit_kb(datetime(2026, 12, 26, 23, 0)) == 1024

    settings.speed_schedule_enabled = True
    assert manager.effective_speed_limit_kb(datetime(2026, 12, 26, 23, 0)) == 96
    assert manager.effective_speed_limit_kb(datetime(2026, 12, 26, 3, 0)) == 96
    assert manager.effective_speed_limit_kb(datetime(2026, 12, 26, 9, 0)) == 256
    status = manager.speed_limit_status()
    assert status["schedule_enabled"] is True
    assert status["base_kb"] == 1024
    assert status["effective_kb"] in (96, 256)

    # 运行时限速生效：全天时段 200 KB/s，基础限速 0（不限速），下载 160KB 至少应耗时 ~0.8s
    settings.speed_schedule = [
        {"start": "00:00", "end": "12:00", "limit_kb": 200},
        {"start": "12:00", "end": "00:00", "limit_kb": 200},
    ]
    settings.download_speed_limit_kb = 0
    payload = make_payload(160 * 1024)
    server = RangeServer(payload, chunk=16 * 1024)
    try:
        videos.details["3701"] = make_detail("3701", server.url, title="时段限速测试")
        started = time.monotonic()
        await manager.start("3701")
        assert await wait_until(lambda: manager.get("3701").status == "completed", timeout=20), manager.get("3701")
        elapsed = time.monotonic() - started
        assert manager.file_path("3701").read_bytes() == payload
        assert elapsed >= 0.6, f"时段限速未生效：耗时 {elapsed:.2f}s"
    finally:
        server.close()


async def test_completed_records_survive_restart(env, tmp_path):
    manager, videos, settings, db = env
    payload = make_payload(150 * 1024)
    server = RangeServer(payload, chunk=32 * 1024)
    try:
        videos.details["3201"] = make_detail("3201", server.url, title="重启持久化测试")
        await manager.start("3201")
        assert await wait_until(lambda: manager.get("3201").status == "completed", timeout=10)

        # 模拟进程重启：关闭旧管理器，用同一个数据库新建管理器
        await manager.shutdown()
        new_manager = DownloadManager(settings, videos, db)  # type: ignore[arg-type]
        await new_manager.init()
        try:
            restored = new_manager.get("3201")
            assert restored is not None
            assert restored.status == "completed"
            assert restored.title == "重启持久化测试"
            assert restored.downloaded == len(payload)
            assert new_manager.file_path("3201").read_bytes() == payload
        finally:
            await new_manager.shutdown()
    finally:
        server.close()


@pytest.mark.parametrize("status", [416, 206])
async def test_bad_segment_response_cannot_complete_download(env, tmp_path, status):
    manager, *_ = env
    output = tmp_path / "bad.mp4"
    record = DownloadRecord(video_id="bad", url="http://localhost/video", total_size=8)
    manager._records["bad"] = record

    def reply(request):
        return httpx.Response(status, headers={"Content-Range": "bytes 1-4/8"}, content=b"abcd")

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        with pytest.raises(AppError):
            await manager._download_segmented(client, record, output, 8, 2)
    assert record.status != "completed"
    assert record.downloaded == 0


async def test_restart_with_fewer_connections_ignores_preallocated_holes(env):
    manager, videos, settings, db = env
    payload = make_payload(128 * 1024)
    server = RangeServer(payload)
    try:
        videos.details["restart"] = make_detail("restart", server.url)
        path = settings.download_dir / "restart.mp4"
        path.write_bytes(payload[:1024] + bytes(len(payload) - 1024))
        partial = DownloadRecord(
            video_id="restart", filename=path.name, status="downloading", total_size=len(payload),
            downloaded=1024, queue_order=2, segments=[
                SegmentModel(start=0, end=65535, downloaded=1024),
                SegmentModel(start=65536, end=len(payload) - 1),
            ],
        )
        await manager._persist(partial)
        await manager._persist(DownloadRecord(video_id="paused", status="paused", queue_order=1))
        await manager.shutdown()
        settings.download_segments = 1
        await manager.init()
        assert await wait_until(lambda: manager.get("restart").status == "completed", timeout=5)
        assert manager.get("paused").status == "paused"
        assert manager.get("restart").queue_order == 2
        assert path.read_bytes() == payload
    finally:
        server.close()


async def test_pause_before_worker_runs_and_reinitialize_empty_queue(env):
    manager, _, _, db = env
    record = await manager.start("early")
    assert (await manager.pause("early"))[0]
    assert record.status == "paused"
    await manager.shutdown()
    await db.execute("DELETE FROM downloads")
    await manager.init()
    assert not manager.snapshot()


async def test_change_directory_keeps_existing_and_legacy_tasks(env, tmp_path):
    manager, _, settings, db = env
    old = settings.download_dir
    output = old / "old.mp4"
    output.write_bytes(b"old")
    await manager.shutdown()
    await db.execute("INSERT INTO downloads (video_id, filename, status) VALUES ('old', 'old.mp4', 'completed')")
    settings.legacy_download_dir = old
    settings.download_dir = tmp_path / "new"
    await manager.init()
    assert manager.file_path("old") == output
    await manager.start("next")
    await manager.pause("next")
    await manager.shutdown()
    settings.download_dir = tmp_path / "third"
    await manager.init()
    assert manager.file_path("old") == output
    assert manager.get("next").download_root == str((tmp_path / "new").resolve())
    assert all("download_root" not in rec for rec in manager.snapshot())
    assert (await manager.delete("old"))[0]
    assert not output.exists()
