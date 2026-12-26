"""下载管理器。

特性：
- 并发队列：同时进行的任务数受 MAX_CONCURRENT_DOWNLOADS 限制，其余排队
- 多连接分段：大文件按 DOWNLOAD_SEGMENTS 切分为多个 Range 分段并行下载
- 断点续传：分段进度持久化到 SQLite，暂停 / 重启 / 失败重试后从断点继续
- 速度限制：全局限速（令牌桶），动态生效
- 实时进度：后台定时器每 0.5 秒通过 WebSocket 广播，并周期性落库
- 自动归档：可选按系列名建立子目录
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from app.config import Settings
from app.core.errors import AppError, DownloadPaused
from app.core.fetcher import USER_AGENT
from app.core.power import execute_power_action
from app.core.schedule import resolve_speed_limit_kb, schedule_status
from app.core.textutil import sanitize_filename
from app.core.timeutil import now_iso
from app.db.database import Database
from app.schemas.download import DownloadRecord, SegmentModel
from app.schemas.video import VideoDetail, VideoStream
from app.services.notify_service import Notifier
from app.services.video_service import VideoService

logger = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024
MULTI_SEGMENT_MIN_SIZE = 16 * 1024 * 1024  # 小于 16MB 的文件不分段
SEGMENT_RETRIES = 3
SINGLE_RETRIES = 3  # 单连接下载遇到网络中断时的最大尝试次数（自动续传）
PROGRESS_SAVE_INTERVAL = 3.0

_DB_COLUMNS = (
    "video_id",
    "title",
    "cover_url",
    "series_title",
    "quality",
    "filename",
    "download_root",
    "url",
    "status",
    "total_size",
    "downloaded",
    "error",
    "retries",
    "priority",
    "queue_order",
    "segments",
    "created_at",
    "completed_at",
    "updated_at",
)


def _check_range(response: httpx.Response, start: int, end: int | None, total: int) -> int:
    """写入前核对资源大小和字节偏移。"""
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("content-range", ""), re.I)
    if not match:
        raise AppError("下载响应缺少有效的 Content-Range")
    first, last, size = map(int, match.groups())
    expected_end = size - 1 if end is None else end
    if first != start or last != expected_end or not first <= last < size or (total and total != size):
        raise AppError("下载响应的字节范围或文件大小不匹配")
    return size


class RateLimiter:
    """简单的令牌桶限速器：consume 会按速率阻塞。rate <= 0 表示不限速。"""

    def __init__(self, rate: float) -> None:
        self.rate = float(rate)
        self.allowance = 0.0
        self.updated = time.monotonic()

    async def consume(self, amount: int) -> None:
        if self.rate <= 0 or amount <= 0:
            return
        now = time.monotonic()
        elapsed = now - self.updated
        self.updated = now
        self.allowance = min(self.allowance + elapsed * self.rate, self.rate) - amount
        if self.allowance < 0:
            await asyncio.sleep(-self.allowance / self.rate)


class DownloadManager:
    def __init__(
        self,
        settings: Settings,
        video_service: VideoService,
        db: Database,
        *,
        notifier: Optional[Notifier] = None,
        power_executor: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self.settings = settings
        self.video_service = video_service
        self.db = db
        self.notifier = notifier
        self._power_executor = power_executor or execute_power_action
        self._records: dict[str, DownloadRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._clients: set[httpx.AsyncClient] = set()
        self._ws_clients: set[Any] = set()
        self._paused_videos: set[str] = set()
        self._speed_state: dict[str, tuple[int, float]] = {}
        self._last_saved: dict[str, float] = {}
        self._limiter = RateLimiter(0)
        self._limiter_rate = 0.0
        self._ticker_task: Optional[asyncio.Task] = None
        self._stopping = False
        self._all_done_armed = False
        self._power_task: Optional[asyncio.Task] = None
        self._power_state: Optional[dict[str, Any]] = None

    # ================================================================== 生命周期
    async def init(self) -> None:
        self._records.clear()
        self._paused_videos.clear()
        self._speed_state.clear()
        self._last_saved.clear()
        # 旧记录只有相对路径。首次升级按原配置补全，之后切换目录只影响新建任务。
        legacy = self.settings.legacy_download_dir or self.settings.download_dir
        await self.db.execute("UPDATE downloads SET download_root = ? WHERE download_root = ''", (str(legacy.resolve()),))
        rows = await self.db.fetchall("SELECT * FROM downloads ORDER BY created_at ASC")
        for row in rows:
            try:
                payload = dict(row)
                payload["segments"] = json.loads(payload.get("segments") or "[]")
                record = DownloadRecord(**payload)
            except Exception as exc:
                logger.warning("跳过损坏的下载记录 %s: %s", row.get("video_id"), exc)
                continue
            if record.status in ("downloading", "queued"):
                # 上次进程退出时未完成的任务，重启后自动继续
                record.status = "queued"
                record.speed = 0.0
            self._records[record.video_id] = record

        self._stopping = False
        self._power_state = None
        self._power_task = None
        # 上次退出时仍有排队任务 → 恢复完成后可触发「全部完成」事件
        self._all_done_armed = any(record.status == "queued" for record in self._records.values())
        if self._ticker_task is None or self._ticker_task.done():
            self._ticker_task = asyncio.create_task(self._ticker(), name="download-ticker")
        if self._records:
            logger.info("已加载 %d 条下载记录，自动恢复未完成任务", len(self._records))
        self.schedule()

    async def shutdown(self) -> None:
        self._stopping = True
        # 退出服务时不执行待定的关机 / 休眠倒计时
        self._power_state = None
        if self._power_task is not None:
            self._power_task.cancel()
            await asyncio.gather(self._power_task, return_exceptions=True)
            self._power_task = None
        if self._ticker_task is not None:
            self._ticker_task.cancel()
            await asyncio.gather(self._ticker_task, return_exceptions=True)
            self._ticker_task = None
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for record in self._records.values():
            if record.status == "downloading":
                record.status = "queued"
                record.speed = 0.0
            await self._safe_persist(record)
        for client in list(self._clients):
            try:
                await client.aclose()
            except Exception:
                pass
        self._clients.clear()

    def on_settings_changed(self) -> None:
        """并发数等配置变更后重新调度队列；限速在 _throttle 中动态读取。"""
        self.schedule()
        state = self._power_state
        if state is not None:
            configured = self._configured_power_action()
            requested_delay = self._power_delay()
            if configured == "none" or configured != state.get("action") or requested_delay != state.get("delay_seconds"):
                try:
                    asyncio.get_running_loop().create_task(self._cancel_power_for_settings())
                except RuntimeError:  # pragma: no cover
                    pass

    async def _cancel_power_for_settings(self) -> None:
        await self.cancel_power_action()

    def effective_speed_limit_kb(self, now: Any = None) -> int:
        """当前生效的全局限速（KB/s）：命中的限速时段优先，否则用基础限速。"""
        effective, _ = resolve_speed_limit_kb(
            self.settings.download_speed_limit_kb,
            list(self.settings.speed_schedule or []),
            bool(self.settings.speed_schedule_enabled),
            now,
        )
        return effective

    def speed_limit_status(self) -> dict[str, Any]:
        """供状态接口展示的限速计划信息。"""
        return schedule_status(
            self.settings.download_speed_limit_kb,
            list(self.settings.speed_schedule or []),
            bool(self.settings.speed_schedule_enabled),
        )

    # ================================================================== 查询
    def get(self, video_id: str) -> Optional[DownloadRecord]:
        return self._records.get(video_id)

    def snapshot(self) -> list[dict[str, Any]]:
        ordered = sorted(self._records.values(), key=lambda r: r.created_at, reverse=True)
        return [record.model_dump() for record in ordered]

    def file_path(self, video_id: str) -> Optional[Path]:
        record = self._records.get(video_id)
        if record is None or not record.filename:
            return None
        try:
            return self._output_path(record)
        except AppError:
            return None

    def counts(self) -> dict[str, int]:
        counts = {"queued": 0, "downloading": 0, "paused": 0, "completed": 0, "failed": 0}
        for record in self._records.values():
            counts[record.status] = counts.get(record.status, 0) + 1
        return counts

    # ================================================================== 对外操作
    async def start(self, video_id: str, quality: Optional[str] = None, force: bool = False) -> DownloadRecord:
        existing = self._records.get(video_id)

        if existing is not None and not force:
            if existing.status == "completed":
                path = self.file_path(video_id)
                if path is not None and path.exists():
                    return existing
            elif existing.status in ("queued", "downloading"):
                if quality:
                    existing.quality = quality
                return existing
            elif existing.status in ("paused", "failed"):
                if quality:
                    existing.quality = quality
                await self._resume(existing)
                return existing

        # 新建任务（或强制重新下载）
        if existing is not None:
            await self._remove(existing, notify=False)

        record = DownloadRecord(
            video_id=video_id,
            quality=quality or self.settings.default_quality,
            download_root=str(self.settings.download_dir.resolve()),
            status="queued",
            queue_order=self._next_queue_order(),
            created_at=now_iso(),
            updated_at=now_iso(),
        )
        self._records[video_id] = record
        self._all_done_armed = True
        if self._power_state:
            await self.cancel_power_action()
        await self._safe_persist(record)
        await self._broadcast_record(record)
        self.schedule()
        return record

    async def do_action(self, video_id: str, action: str) -> tuple[bool, str]:
        if action == "pause":
            return await self.pause(video_id)
        if action in ("resume", "retry"):
            return await self.resume(video_id)
        if action == "delete":
            return await self.delete(video_id)
        if action == "priority_up":
            return await self.adjust_priority(video_id, 1)
        if action == "priority_down":
            return await self.adjust_priority(video_id, -1)
        return False, "无效的操作"

    def _next_queue_order(self) -> int:
        return max((int(record.queue_order or 0) for record in self._records.values()), default=0) + 1

    def _movable_records(self) -> list[DownloadRecord]:
        """可调整顺序的任务（排队中 / 已暂停），按当前调度顺序排列。"""
        return sorted(
            (record for record in self._records.values() if record.status in ("queued", "paused")),
            key=lambda r: (-int(r.priority or 0), int(r.queue_order or 0), r.created_at or ""),
        )

    async def reorder(self, video_ids: list[str]) -> tuple[bool, str]:
        """按给定顺序重排排队中/已暂停任务的队列（同优先级内按 queue_order 调度）。"""
        requested = dict.fromkeys(raw.strip() for raw in video_ids if raw and raw.strip())
        if not requested:
            return False, "任务列表不能为空"
        movable = {record.video_id: record for record in self._movable_records()}
        invalid = [video_id for video_id in requested if video_id not in movable]
        if invalid:
            return False, "只能调整排队中或已暂停任务的顺序"
        ordered = list(requested) + [vid for vid in movable if vid not in requested]
        now = now_iso()
        await self.db.executemany(
            "UPDATE downloads SET queue_order = ?, updated_at = ? WHERE video_id = ?",
            [(index, now, vid) for index, vid in enumerate(ordered, start=1)],
        )
        for index, vid in enumerate(ordered, start=1):
            movable[vid].queue_order = index
            movable[vid].updated_at = now
        if self._ws_clients:
            await self._broadcast({"type": "snapshot", "data": self.snapshot()})
        self.schedule()
        return True, f"已更新队列顺序（{len(requested)} 个任务）"

    async def adjust_priority(self, video_id: str, delta: int) -> tuple[bool, str]:
        """调整排队中或已暂停任务的调度优先级（-1 低 / 0 普通 / 1 高）。"""
        record = self._records.get(video_id)
        if record is None:
            return False, "任务不存在"
        if record.status not in ("queued", "paused"):
            return False, "只有排队中或已暂停的任务可以调整优先级"
        old = int(record.priority or 0)
        new = max(-1, min(1, old + delta))
        if new == old:
            return False, ("已经是最高的优先级" if delta > 0 else "已经是最低的优先级")
        record.priority = new
        record.updated_at = now_iso()
        await self._safe_persist(record)
        await self._broadcast_record(record)
        self.schedule()
        label = {1: "高", 0: "普通", -1: "低"}[new]
        return True, f"优先级已调整为「{label}」"

    async def pause(self, video_id: str) -> tuple[bool, str]:
        record = self._records.get(video_id)
        if record is None:
            return False, "任务不存在"
        if record.status == "paused":
            return True, "任务已暂停"
        if record.status == "completed":
            return False, "任务已完成，无需暂停"
        if record.status == "failed":
            return False, "任务已失败，请重试或删除"

        task = self._tasks.get(video_id)
        if task is None:
            # 还在排队、尚未开始
            record.status = "paused"
            record.speed = 0.0
            record.updated_at = now_iso()
            await self._safe_persist(record)
            await self._broadcast_record(record)
            return True, "已暂停"

        self._paused_videos.add(video_id)
        try:
            await asyncio.wait({task}, timeout=8.0)
        except Exception:  # pragma: no cover
            pass
        if record.status == "paused":
            return True, "已暂停"
        return True, "正在暂停，稍候生效"

    async def resume(self, video_id: str) -> tuple[bool, str]:
        record = self._records.get(video_id)
        if record is None:
            return False, "任务不存在"
        if record.status in ("queued", "downloading"):
            return True, "任务已在进行中"
        if record.status == "completed":
            return False, "任务已完成"
        await self._resume(record)
        return True, "已恢复下载"

    async def delete(self, video_id: str) -> tuple[bool, str]:
        record = self._records.get(video_id)
        if record is None:
            return False, "任务不存在"
        await self._remove(record, notify=True)
        return True, "已删除任务与本地文件"

    async def start_many(self, video_ids: list[str], quality: Optional[str] = None) -> list[DownloadRecord]:
        """批量创建下载任务（去重；已存在的任务按 start 语义返回已有/恢复记录）。"""
        records: list[DownloadRecord] = []
        seen: set[str] = set()
        for raw_id in video_ids:
            video_id = (raw_id or "").strip()
            if not video_id or video_id in seen:
                continue
            seen.add(video_id)
            records.append(await self.start(video_id, quality=quality))
        return records

    async def batch(self, action: str) -> tuple[int, str]:
        """批量操作：pause_all / resume_all / clear_completed。返回 (影响任务数, 提示)。"""
        if action == "pause_all":
            ids = [
                record.video_id
                for record in self._records.values()
                if record.status in ("downloading", "queued")
            ]
            if ids:
                await asyncio.gather(*(self.pause(video_id) for video_id in ids), return_exceptions=True)
            return len(ids), (f"已暂停 {len(ids)} 个任务" if ids else "没有正在下载或排队的任务")

        if action == "resume_all":
            ids = [r.video_id for r in self._records.values() if r.status == "paused"]
            for video_id in ids:
                await self.resume(video_id)
            return len(ids), (f"已继续 {len(ids)} 个任务" if ids else "没有已暂停的任务")

        if action == "clear_completed":
            ids = [r.video_id for r in self._records.values() if r.status == "completed"]
            for video_id in ids:
                await self.delete(video_id)
            return len(ids), (f"已清理 {len(ids)} 个已完成任务及本地文件" if ids else "没有已完成的任务")

        raise ValueError(f"未知的批量操作: {action}")

    # ================================================================== 内部：任务调度
    async def _resume(self, record: DownloadRecord) -> None:
        self._paused_videos.discard(record.video_id)
        self._all_done_armed = True
        if record.status == "failed":
            record.retries += 1
        record.status = "queued"
        if self._power_state:
            await self.cancel_power_action()
        record.error = ""
        record.speed = 0.0
        record.updated_at = now_iso()
        await self._safe_persist(record)
        await self._broadcast_record(record)
        self.schedule()

    async def _remove(self, record: DownloadRecord, *, notify: bool) -> None:
        video_id = record.video_id
        task = self._tasks.get(video_id)
        self._paused_videos.discard(video_id)
        self._records.pop(video_id, None)
        self._speed_state.pop(video_id, None)
        self._last_saved.pop(video_id, None)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._tasks.pop(video_id, None)

        if record.filename:
            try:
                output = self._output_path(record)
                if output.exists():
                    output.unlink()
                self._cleanup_empty_parents(output.parent, record)
            except (OSError, AppError) as exc:
                logger.warning("删除本地文件失败 %s: %s", record.filename, exc)
        await self.db.execute("DELETE FROM downloads WHERE video_id = ?", (video_id,))
        if notify:
            await self._broadcast({"type": "removed", "data": {"video_id": video_id}})
        self.schedule()

    def schedule(self) -> None:
        if self._stopping:
            return
        limit = max(1, int(self.settings.max_concurrent_downloads))
        if len(self._tasks) >= limit:
            return
        waiting = sorted(
            (
                record
                for record in self._records.values()
                if record.status == "queued" and record.video_id not in self._tasks
            ),
            # 高优先级（1）先于普通（0）先于低（-1），同优先级按手动队列顺序再按创建时间
            key=lambda r: (-int(r.priority or 0), int(r.queue_order or 0), r.created_at or ""),
        )
        for record in waiting:
            if len(self._tasks) >= limit:
                break
            video_id = record.video_id
            task = asyncio.create_task(self._run(video_id), name=f"download-{video_id}")
            self._tasks[video_id] = task
            task.add_done_callback(lambda done, vid=video_id: self._on_task_done(vid, done))

    def _on_task_done(self, video_id: str, task: asyncio.Task) -> None:
        if self._tasks.get(video_id) is task:
            self._tasks.pop(video_id, None)
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                logger.error("下载任务 %s 异常退出: %r", video_id, exc)
        self.schedule()

    async def _run(self, video_id: str) -> None:
        record = self._records.get(video_id)
        if record is None:
            return
        record.status = "downloading"
        record.error = ""
        record.speed = 0.0
        record.updated_at = now_iso()
        self._speed_state.pop(video_id, None)
        await self._broadcast_record(record)

        try:
            if video_id in self._paused_videos:
                raise DownloadPaused
            await self._execute(record)
        except DownloadPaused:
            record.status = "paused"
            record.error = ""
            logger.info("下载已暂停: %s", record.title or video_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            record.status = "failed"
            record.error = str(exc) or exc.__class__.__name__
            logger.warning("下载失败 %s: %s", record.title or video_id, record.error)
        finally:
            # 任务可能已被删除（记录不在容器中），此时不再回写与广播
            if self._records.get(video_id) is record:
                record.updated_at = now_iso()
                if record.status != "downloading":
                    record.speed = 0.0
                self._speed_state.pop(video_id, None)
                await self._safe_persist(record)
                await self._broadcast_record(record)
                if record.status == "completed":
                    await self._notify_completed(record)
                    await self._check_all_done()
                elif record.status == "failed":
                    await self._notify_failed(record)

    # ================================================================== 内部：通知与全部完成收尾
    async def _notify_completed(self, record: DownloadRecord) -> None:
        if self.notifier is None:
            return
        try:
            await self.notifier.notify_task_completed(record)
        except Exception as exc:  # pragma: no cover - 通知失败不影响下载
            logger.warning("发送完成通知失败 %s: %s", record.video_id, exc)

    async def _notify_failed(self, record: DownloadRecord) -> None:
        if self.notifier is None:
            return
        try:
            await self.notifier.notify_task_failed(record)
        except Exception as exc:  # pragma: no cover
            logger.warning("发送失败通知失败 %s: %s", record.video_id, exc)

    def _configured_power_action(self) -> str:
        action = str(getattr(self.settings, "post_download_action", "none") or "none").lower()
        return action if action in ("sleep", "shutdown") else "none"

    def _power_delay(self) -> int:
        try:
            delay = int(getattr(self.settings, "post_download_delay_seconds", 60) or 0)
        except (TypeError, ValueError):
            delay = 60
        return max(0, min(3600, delay))

    async def _check_all_done(self) -> None:
        """在所有任务成功完成时触发一次「全部下载完成」（Webhook / WS / 自动收尾动作）。"""
        if not self._all_done_armed:
            return
        records = list(self._records.values())
        if not records or any(record.status != "completed" for record in records):
            return
        self._all_done_armed = False
        count = len(records)
        action = self._configured_power_action()
        delay = self._power_delay()
        message = f"共 {count} 个下载任务已全部完成"
        if self.notifier is not None:
            try:
                await self.notifier.notify_all_completed(count, action=action, delay_seconds=delay if action != "none" else 0)
            except Exception as exc:  # pragma: no cover
                logger.warning("发送全部完成通知失败: %s", exc)
        # 通知期间可能已加入新任务或变更电源设置。
        if self._all_done_armed or self._stopping or not self._records:
            return
        if action != self._configured_power_action() or delay != self._power_delay():
            action = "none"
        payload: dict[str, Any] = {
            "title": "全部下载完成",
            "message": message,
            "count": count,
            "action": action,
            "delay_seconds": 0,
            "deadline": None,
        }
        if action != "none":
            self._start_power_countdown(action, delay)
            if self._power_state is not None:
                payload["delay_seconds"] = self._power_state["delay_seconds"]
                payload["deadline"] = self._power_state["deadline"]
        await self._broadcast({"type": "all_completed", "data": payload})

    def _start_power_countdown(self, action: str, delay: int) -> None:
        self._cancel_power_task()
        delay = max(0, min(3600, int(delay)))
        deadline_ts = time.time() + delay
        deadline_iso = datetime.fromtimestamp(deadline_ts).astimezone().isoformat(timespec="seconds")
        self._power_state = {
            "action": action,
            "delay_seconds": delay,
            "deadline": deadline_iso,
            "deadline_ts": deadline_ts,
        }
        self._power_task = asyncio.create_task(
            self._run_power_countdown(action, deadline_ts, deadline_iso), name="power-action"
        )

    def _cancel_power_task(self) -> None:
        task = self._power_task
        self._power_task = None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def _run_power_countdown(self, action: str, deadline_ts: float, deadline_iso: str) -> None:
        label = "关机" if action == "shutdown" else "休眠"
        try:
            remaining = deadline_ts - time.time()
            if remaining > 0:
                await asyncio.sleep(remaining)
            state = self._power_state
            if state is None or state.get("deadline") != deadline_iso:
                return
            if (
                self._stopping or not self._records
                or self._configured_power_action() != action
                or self._power_delay() != state["delay_seconds"]
                or any(r.status != "completed" for r in self._records.values())
            ):
                await self.cancel_power_action()
                return
            self._power_state = None
            logger.warning("全部下载完成，开始执行自动%s", label)
            try:
                await asyncio.to_thread(self._power_executor, action)
                await self._broadcast(
                    {"type": "power_executed", "data": {"action": action, "success": True, "message": f"已执行自动{label}"}}
                )
            except Exception as exc:
                logger.error("执行自动%s失败: %s", label, exc)
                await self._broadcast(
                    {
                        "type": "power_executed",
                        "data": {"action": action, "success": False, "message": f"自动{label}失败：{exc}"},
                    }
                )
        except asyncio.CancelledError:
            return
        finally:
            if self._power_task is asyncio.current_task():
                self._power_task = None

    async def cancel_power_action(self) -> tuple[bool, str]:
        """取消即将执行的自动关机 / 休眠。"""
        state = self._power_state
        if state is None:
            return False, "当前没有待执行的收尾动作"
        action = str(state.get("action") or "shutdown")
        label = "关机" if action == "shutdown" else "休眠"
        self._power_state = None
        task = self._power_task
        self._power_task = None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await self._broadcast({"type": "power_cancelled", "data": {"action": action, "message": f"已取消自动{label}"}})
        return True, f"已取消自动{label}"

    def power_status(self) -> dict[str, Any]:
        state = self._power_state
        remaining = 0
        if state is not None:
            remaining = max(0, int(math.ceil(float(state.get("deadline_ts", 0)) - time.time())))
        return {
            "action": self._configured_power_action(),
            "delay_seconds": self._power_delay(),
            "pending": state is not None,
            "pending_action": state.get("action") if state is not None else None,
            "deadline": state.get("deadline") if state is not None else None,
            "remaining_seconds": remaining,
            "supported_actions": ["none", "sleep", "shutdown"],
        }

    # ================================================================== 内部：下载流程
    async def _execute(self, record: DownloadRecord) -> None:
        detail = await self.video_service.get_detail(record.video_id)
        if self._records.get(record.video_id) is not record:
            return
        if record.video_id in self._paused_videos:
            raise DownloadPaused

        stream = self._pick_stream(detail, record.quality or self.settings.default_quality)
        if stream is None:
            raise AppError("没有可用的视频流地址")
        self._apply_metadata(record, detail, stream)

        output = self._output_path(record)
        output.parent.mkdir(parents=True, exist_ok=True)
        await self._download(record, output)

    def _pick_stream(self, detail: VideoDetail, preferred_quality: str) -> Optional[VideoStream]:
        if not detail.streams:
            return None
        preferred = (preferred_quality or "").lower()
        for stream in detail.streams:
            if stream.quality.lower() == preferred:
                return stream
        return detail.streams[0]

    def _apply_metadata(self, record: DownloadRecord, detail: VideoDetail, stream: VideoStream) -> None:
        record.title = detail.title or record.title or record.video_id
        record.cover_url = detail.cover_url or record.cover_url
        record.series_title = detail.series_title or ""
        record.quality = stream.quality
        record.url = stream.url
        if not record.filename:
            record.filename = self._build_filename(record, stream)

    def _build_filename(self, record: DownloadRecord, stream: VideoStream) -> str:
        title = sanitize_filename(record.title, max_length=110, fallback=record.video_id)
        name = sanitize_filename(
            f"{title} ({record.video_id})", max_length=130, fallback=record.video_id
        )
        filename = f"{name}.mp4"
        if self.settings.auto_group_by_series and record.series_title:
            series_dir = sanitize_filename(record.series_title, max_length=60, fallback="series")
            return f"{series_dir}/{filename}"
        return filename

    def _output_path(self, record: DownloadRecord) -> Path:
        root = Path(record.download_root or self.settings.download_dir).resolve()
        target = (root / record.filename).resolve()
        if root not in target.parents:
            raise AppError("非法的文件路径")
        return target

    def _cleanup_empty_parents(self, directory: Path, record: DownloadRecord) -> None:
        root = Path(record.download_root or self.settings.download_dir).resolve()
        current = directory.resolve()
        while current != root and root in current.parents:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    def _make_client(self) -> httpx.AsyncClient:
        proxy = None
        if self.settings.use_download_proxy and self.settings.download_proxy_url:
            proxy = self.settings.download_proxy_url
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=15.0, read=60.0, write=30.0),
            proxy=proxy,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=16),
            headers={"User-Agent": USER_AGENT, "Referer": self.settings.base_url + "/", "Accept-Encoding": "identity"},
        )
        self._clients.add(client)
        return client

    async def _throttle(self, amount: int) -> None:
        rate = max(0, int(self.effective_speed_limit_kb())) * 1024
        if rate <= 0:
            return
        if rate != self._limiter_rate:
            self._limiter = RateLimiter(rate)
            self._limiter_rate = rate
        await self._limiter.consume(amount)

    async def _download(self, record: DownloadRecord, output: Path) -> None:
        client = self._make_client()
        try:
            total, accept_ranges = await self._probe(client, record.url)
            if record.total_size and total and total != record.total_size:
                record.segments = []
                record.downloaded = 0
            record.total_size = total or 0
            segment_count = max(1, min(8, int(self.settings.download_segments)))
            if total >= MULTI_SEGMENT_MIN_SIZE and accept_ranges and segment_count > 1:
                await self._download_segmented(client, record, output, total, segment_count)
            else:
                await self._download_single(client, record, output, total)
        finally:
            self._clients.discard(client)
            try:
                await client.aclose()
            except Exception:  # pragma: no cover
                pass

    async def _probe(self, client: httpx.AsyncClient, url: str) -> tuple[int, bool]:
        """探测文件大小与是否支持 Range。返回 (total_size, accept_ranges)。"""
        try:
            async with client.stream("GET", url, headers={"Range": "bytes=0-0"}) as resp:
                if resp.status_code == 206:
                    return _check_range(resp, 0, 0, 0), True
                if resp.status_code == 200:
                    length = resp.headers.get("content-length", "")
                    return (int(length) if length.isdigit() else 0), False
                raise AppError(f"获取视频信息失败：HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            raise AppError(f"无法连接视频源：{exc}") from exc

    async def _download_single(
        self, client: httpx.AsyncClient, record: DownloadRecord, output: Path, total: int
    ) -> None:
        """单连接下载（不支持 Range 或小文件）。连接中断或不完整时自动从已写入位置重试续传。"""
        # 分段文件已预分配到完整长度，切换单连接时只能沿用连续写完的前缀。
        downloaded = 0
        for segment in record.segments:
            if segment.start != downloaded or not 0 <= segment.downloaded <= segment.end - segment.start + 1:
                break
            downloaded += segment.downloaded
        actual = output.stat().st_size if output.exists() else 0
        if total and downloaded == actual == total:
            record.downloaded = total
            await self._finish(record, output)
            return
        if downloaded > actual or (total and downloaded >= total):
            downloaded = 0

        attempts = 0
        while True:
            attempts += 1
            record.downloaded = downloaded
            record.segments = [SegmentModel(start=0, end=max(total - 1, 0), downloaded=downloaded)]
            headers: dict[str, str] = {}
            if downloaded > 0:
                headers["Range"] = f"bytes={downloaded}-"

            try:
                async with client.stream("GET", record.url, headers=headers) as resp:
                    if resp.status_code == 206:
                        total = _check_range(resp, downloaded, None, total)
                    elif resp.status_code == 200:
                        # 服务器忽略 Range 时整文件重写。
                        downloaded = 0
                        length = resp.headers.get("content-length", "")
                        if length.isdigit():
                            if total and total != int(length):
                                raise AppError("下载过程中源文件大小发生变化")
                            total = int(length)
                    else:
                        raise AppError(f"下载请求失败：HTTP {resp.status_code}")

                    record.total_size = total
                    record.downloaded = downloaded
                    record.segments[0].downloaded = downloaded
                    record.segments[0].end = max(total - 1, 0)
                    with open(output, "r+b" if downloaded else "wb") as file:
                        if downloaded:
                            file.seek(downloaded)
                            file.truncate()
                        async for chunk in resp.aiter_bytes(CHUNK_SIZE):
                            if self._records.get(record.video_id) is not record:
                                raise asyncio.CancelledError
                            if record.video_id in self._paused_videos:
                                raise DownloadPaused
                            if not chunk:
                                continue
                            if total and downloaded + len(chunk) > total:
                                raise AppError("下载数据超出文件大小")
                            file.write(chunk)
                            downloaded += len(chunk)
                            record.downloaded = downloaded
                            record.segments[0].downloaded = downloaded
                            await self._throttle(len(chunk))
                        file.flush()
            except (httpx.HTTPError, OSError) as exc:
                if attempts >= SINGLE_RETRIES:
                    raise AppError(f"下载中断：{exc}") from exc
                logger.warning(
                    "单连接下载中断（第 %d 次尝试），%.1f 秒后从 %d 字节处续传: %s",
                    attempts, attempts * 0.8, record.downloaded, exc,
                )
                await asyncio.sleep(attempts * 0.8)
                continue

            if total and record.downloaded < total:
                if attempts >= SINGLE_RETRIES:
                    raise AppError(f"下载不完整（{record.downloaded}/{total} 字节），可重试续传")
                await asyncio.sleep(attempts * 0.8)
                continue

            await self._finish(record, output)
            return

    async def _download_segmented(
        self,
        client: httpx.AsyncClient,
        record: DownloadRecord,
        output: Path,
        total: int,
        count: int,
    ) -> None:
        reusable = (
            len(record.segments) == count
            and record.segments[0].start == 0
            and record.segments[-1].end == total - 1
            and output.exists()
            and output.stat().st_size == total
            and all(a.end + 1 == b.start for a, b in zip(record.segments, record.segments[1:]))
            and all(
                seg.start <= seg.end and 0 <= seg.downloaded <= seg.end - seg.start + 1
                for seg in record.segments
            )
        )

        if not reusable:
            segments: list[SegmentModel] = []
            chunk = total // count
            start = 0
            for index in range(count):
                end = total - 1 if index == count - 1 else start + chunk - 1
                segments.append(SegmentModel(start=start, end=end, downloaded=0))
                start = end + 1
            record.segments = segments
            record.downloaded = 0
            with open(output, "wb") as file:
                file.truncate(total)
        else:
            record.downloaded = sum(seg.downloaded for seg in record.segments)

        results = await asyncio.gather(
            *(self._segment_worker(client, record, output, index) for index in range(len(record.segments))),
            return_exceptions=True,
        )
        errors = [result for result in results if isinstance(result, BaseException)]
        if errors:
            if any(isinstance(err, DownloadPaused) for err in errors):
                raise DownloadPaused
            real = next((err for err in errors if not isinstance(err, asyncio.CancelledError)), errors[0])
            if isinstance(real, AppError):
                raise real
            raise AppError(str(real) or real.__class__.__name__)

        record.downloaded = sum(seg.downloaded for seg in record.segments)
        await self._finish(record, output)

    async def _segment_worker(
        self, client: httpx.AsyncClient, record: DownloadRecord, output: Path, index: int
    ) -> None:
        segment = record.segments[index]
        attempts = 0
        while True:
            position = segment.start + segment.downloaded
            if position > segment.end:
                return
            headers = {"Range": f"bytes={position}-{segment.end}"}
            try:
                async with client.stream("GET", record.url, headers=headers) as resp:
                    if resp.status_code == 200:
                        raise AppError("视频服务器不支持分段下载")
                    if resp.status_code != 206:
                        raise AppError(f"分段下载失败：HTTP {resp.status_code}")
                    _check_range(resp, position, segment.end, record.total_size)

                    with open(output, "r+b") as file:
                        file.seek(position)
                        async for chunk in resp.aiter_bytes(CHUNK_SIZE):
                            if self._records.get(record.video_id) is not record:
                                raise asyncio.CancelledError
                            if record.video_id in self._paused_videos:
                                raise DownloadPaused
                            if not chunk:
                                continue
                            if segment.start + segment.downloaded + len(chunk) > segment.end + 1:
                                raise AppError("下载数据超出分段范围")
                            file.write(chunk)
                            segment.downloaded += len(chunk)
                            record.downloaded = sum(seg.downloaded for seg in record.segments)
                            await self._throttle(len(chunk))
                if segment.start + segment.downloaded > segment.end:
                    return
                attempts += 1
                if attempts >= SEGMENT_RETRIES:
                    raise AppError("分段下载未完成（连接被中断）")
            except (httpx.HTTPError, OSError) as exc:
                attempts += 1
                if attempts >= SEGMENT_RETRIES:
                    raise AppError(f"分段下载失败：{exc}") from exc
            await asyncio.sleep(0.5 * attempts)

    async def _finish(self, record: DownloadRecord, output: Path) -> None:
        actual = output.stat().st_size
        if not actual or actual != record.downloaded or (record.total_size and actual != record.total_size):
            raise AppError("下载文件大小与进度不一致")
        record.total_size = actual
        record.status = "completed"
        record.error = ""
        record.speed = 0.0
        record.completed_at = now_iso()
        record.updated_at = record.completed_at
        logger.info("下载完成: %s -> %s", record.title or record.video_id, record.filename)

    # ================================================================== 内部：持久化与广播
    async def _safe_persist(self, record: DownloadRecord) -> None:
        try:
            async with self.db.transaction():
                if self._records.get(record.video_id) is record:
                    await self._persist(record)
        except Exception as exc:  # pragma: no cover
            logger.warning("持久化下载记录失败 %s: %s", record.video_id, exc)

    async def _persist(self, record: DownloadRecord) -> None:
        data = record.model_dump()
        data["download_root"] = record.download_root or str(self.settings.download_dir.resolve())
        data["segments"] = json.dumps(data["segments"], ensure_ascii=False)
        values = [data.get(col) for col in _DB_COLUMNS]
        placeholders = ", ".join("?" for _ in _DB_COLUMNS)
        updates = ", ".join(f"{col}=excluded.{col}" for col in _DB_COLUMNS if col != "video_id")
        await self.db.execute(
            f"INSERT INTO downloads ({', '.join(_DB_COLUMNS)}) VALUES ({placeholders}) "
            f"ON CONFLICT(video_id) DO UPDATE SET {updates}",
            values,
        )

    async def _ticker(self) -> None:
        while True:
            try:
                await asyncio.sleep(0.5)
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover
                logger.debug("进度定时器异常: %s", exc)

    async def _tick(self) -> None:
        now = time.monotonic()
        for record in list(self._records.values()):
            if record.status != "downloading":
                continue
            previous_bytes, previous_time = self._speed_state.get(
                record.video_id, (record.downloaded, now)
            )
            elapsed = max(now - previous_time, 1e-6)
            instant = max(0.0, (record.downloaded - previous_bytes) / elapsed)
            self._speed_state[record.video_id] = (record.downloaded, now)
            record.speed = instant if record.speed <= 0 else record.speed * 0.6 + instant * 0.4
            await self._broadcast_record(record)
            if record.status == "downloading" and now - self._last_saved.get(record.video_id, 0.0) >= PROGRESS_SAVE_INTERVAL:
                self._last_saved[record.video_id] = now
                await self._safe_persist(record)

    async def register_ws(self, websocket: Any) -> None:
        self._ws_clients.add(websocket)
        await self._send(websocket, {"type": "snapshot", "data": self.snapshot()})
        await self._send(websocket, {"type": "power", "data": self.power_status()})

    def unregister_ws(self, websocket: Any) -> None:
        self._ws_clients.discard(websocket)

    async def _send(self, websocket: Any, payload: dict[str, Any]) -> None:
        try:
            await websocket.send_json(payload)
        except Exception:
            self._ws_clients.discard(websocket)

    async def _broadcast_record(self, record: DownloadRecord) -> None:
        if not self._ws_clients:
            return
        await self._broadcast({"type": "download", "data": record.model_dump()})

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._ws_clients:
            return
        for websocket in list(self._ws_clients):
            await self._send(websocket, payload)
