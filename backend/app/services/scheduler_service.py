"""定时计划任务服务。

按服务器本地时间调度三类动作：
- backup：生成 JSON 备份到 data/backups/，按保留份数轮换，并记录最近导出时间
- health_cleanup：执行数据体检并自动清理安全项（不处理未关联文件）
- cache_cleanup：清理视频内存缓存与全部图片缓存

next_run_at 以带时区的 ISO 字符串持久化，服务重启后按持久化计划继续运行；
停机期间错过的任务在下次检查时补跑一次（不会连跑多次）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from app.config import Settings
from app.core.errors import AppError, BadRequestError, NotFoundError
from app.core.timeutil import now_iso
from app.db.database import Database
from app.schemas.schedule import ScheduledJobCreate, ScheduledJobUpdate

logger = logging.getLogger(__name__)

_BACKUP_NAME_RE = re.compile(r"^hanime1server-backup-(\d{8})-(\d{6})(?:-(\d{1,3}))?\.json$")
_DEFAULT_NAMES = {
    "backup": "自动备份",
    "health_cleanup": "体检并清理",
    "cache_cleanup": "清理缓存",
}
SAFE_CLEANUP_ACTIONS = [
    "missing_download_records",
    "temp_files",
    "unused_image_cache",
    "orphan_playlist_items",
    "broken_records",
]
DEFAULT_TICK_SECONDS = 15.0
MAX_RUN_HISTORY = 500  # 仅保留最近 N 条执行记录，防止数据库无限增长
VALID_RUN_STATUS = ("success", "failed")
VALID_RUN_SOURCES = ("manual", "schedule")


def _local_tz():
    return datetime.now().astimezone().tzinfo


def _now() -> datetime:
    return datetime.now().astimezone()


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=_local_tz())
    return parsed


def _iso(value: datetime) -> str:
    return value.astimezone().isoformat(timespec="seconds")


def compute_next_run(
    trigger: str,
    time_str: str,
    interval_minutes: int,
    now: Optional[datetime] = None,
) -> datetime:
    """计算下一次运行时间（服务器本地时间，带时区）。"""
    current = now or _now()
    if trigger == "interval":
        return current + timedelta(minutes=max(15, int(interval_minutes or 360)))
    try:
        hour, minute = (int(part) for part in str(time_str).split(":", 1))
    except (ValueError, AttributeError):
        hour, minute = 3, 30
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        hour, minute = 3, 30
    candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= current:
        candidate += timedelta(days=1)
    return candidate


def _archive_sort_key(name: str) -> tuple[str, int]:
    match = _BACKUP_NAME_RE.match(name)
    if not match:
        return ("", 0)
    return (match.group(1) + match.group(2), int(match.group(3) or 0))


class SchedulerService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        backup_service: Any = None,
        maintenance_service: Any = None,
        video_service: Any = None,
        media_service: Any = None,
        *,
        notifier: Any = None,
        tick_seconds: float = DEFAULT_TICK_SECONDS,
    ) -> None:
        self.settings = settings
        self.db = db
        self.backup_service = backup_service
        self.maintenance_service = maintenance_service
        self.video_service = video_service
        self.media_service = media_service
        self.notifier = notifier
        self.tick_seconds = tick_seconds
        self._task: Optional[asyncio.Task] = None
        self._run_lock = asyncio.Lock()
        self._stopping = False

    # ------------------------------------------------------------------ 任务 CRUD
    @staticmethod
    def _row_to_job(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "name": row["name"],
            "action": row["action"],
            "trigger": row["trigger"],
            "time": row["time"],
            "interval_minutes": int(row["interval_minutes"]),
            "enabled": bool(row["enabled"]),
            "backup_keep": int(row["backup_keep"]),
            "backup_include_settings": bool(row["backup_include_settings"]),
            "next_run_at": row["next_run_at"],
            "last_run_at": row["last_run_at"],
            "last_status": row["last_status"],
            "last_message": row["last_message"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    async def list_jobs(self) -> list[dict[str, Any]]:
        rows = await self.db.fetchall("SELECT * FROM scheduled_jobs ORDER BY id ASC")
        return [self._row_to_job(row) for row in rows]

    async def get_job(self, job_id: int) -> dict[str, Any]:
        row = await self.db.fetchone("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,))
        if row is None:
            raise NotFoundError("计划任务不存在")
        return self._row_to_job(row)

    async def create_job(self, payload: ScheduledJobCreate) -> dict[str, Any]:
        data = payload.model_dump()
        name = (data["name"] or "").strip()[:40] or _DEFAULT_NAMES.get(data["action"], "计划任务")
        now = _now()
        next_run = _iso(compute_next_run(data["trigger"], data["time"], data["interval_minutes"], now=now))
        stamp = now_iso()
        job_id = await self.db.insert(
            """
            INSERT INTO scheduled_jobs
                (name, action, trigger, time, interval_minutes, enabled, backup_keep,
                 backup_include_settings, next_run_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                data["action"],
                data["trigger"],
                data["time"],
                int(data["interval_minutes"]),
                1 if data["enabled"] else 0,
                int(data["backup_keep"]),
                1 if data["backup_include_settings"] else 0,
                next_run,
                stamp,
                stamp,
            ),
        )
        logger.info("已创建计划任务 #%s「%s」动作=%s 下次=%s", job_id, name, data["action"], next_run)
        return await self.get_job(job_id)

    async def update_job(self, job_id: int, payload: ScheduledJobUpdate) -> dict[str, Any]:
        existing = await self.get_job(job_id)
        updates = payload.model_dump(exclude_unset=True, exclude_none=True)
        merged = {**existing, **updates}
        if "name" in updates:
            merged["name"] = (
                (updates["name"] or "").strip()[:40] or _DEFAULT_NAMES.get(merged["action"], "计划任务")
            )
        recompute = any(key in updates for key in ("trigger", "time", "interval_minutes", "enabled"))
        next_run = existing["next_run_at"]
        if recompute or not next_run:
            next_run = _iso(compute_next_run(merged["trigger"], merged["time"], merged["interval_minutes"]))
        await self.db.execute(
            """
            UPDATE scheduled_jobs SET name=?, action=?, trigger=?, time=?, interval_minutes=?, enabled=?,
                backup_keep=?, backup_include_settings=?, next_run_at=?, updated_at=? WHERE id=?
            """,
            (
                merged["name"],
                merged["action"],
                merged["trigger"],
                merged["time"],
                int(merged["interval_minutes"]),
                1 if merged["enabled"] else 0,
                int(merged["backup_keep"]),
                1 if merged["backup_include_settings"] else 0,
                next_run,
                now_iso(),
                job_id,
            ),
        )
        return await self.get_job(job_id)

    async def delete_job(self, job_id: int) -> bool:
        await self.get_job(job_id)
        await self.db.execute("DELETE FROM scheduled_jobs WHERE id = ?", (job_id,))
        logger.info("已删除计划任务 #%s（执行历史保留）", job_id)
        return True

    # ------------------------------------------------------------------ 执行历史
    @staticmethod
    def _row_to_run(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "job_id": int(row["job_id"]),
            "job_name": row["job_name"],
            "action": row["action"],
            "source": row["source"],
            "status": row["status"],
            "message": row["message"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_ms": int(row["duration_ms"] or 0),
            "alert_sent": bool(row["alert_sent"]),
            "alert_detail": row["alert_detail"],
        }

    async def _get_run(self, run_id: int) -> Optional[dict[str, Any]]:
        row = await self.db.fetchone("SELECT * FROM schedule_runs WHERE id = ?", (run_id,))
        return self._row_to_run(row) if row is not None else None

    async def _failure_streak(self, job_id: int) -> int:
        """该任务截至上一次执行的连续失败次数（遇到成功即清零）。"""
        rows = await self.db.fetchall(
            "SELECT status FROM schedule_runs WHERE job_id = ? ORDER BY id DESC LIMIT 100",
            (job_id,),
        )
        streak = 0
        for row in rows:
            if row["status"] != "failed":
                break
            streak += 1
        return streak

    async def _trim_runs(self) -> None:
        await self.db.execute(
            "DELETE FROM schedule_runs WHERE id NOT IN "
            "(SELECT id FROM schedule_runs ORDER BY id DESC LIMIT ?)",
            (MAX_RUN_HISTORY,),
        )

    async def list_runs(
        self,
        *,
        job_id: Optional[int] = None,
        status: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(100, int(limit or 20)))
        offset = max(0, int(offset or 0))
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(int(job_id))
        if status:
            if status not in VALID_RUN_STATUS:
                raise BadRequestError("无效的执行状态筛选")
            clauses.append("status = ?")
            params.append(status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = await self.db.fetchone(
            f"SELECT COUNT(*) AS total FROM schedule_runs {where_sql}", params
        )
        rows = await self.db.fetchall(
            f"SELECT * FROM schedule_runs {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        summary_row = await self.db.fetchone(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END), 0) AS success, "
            "COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0) AS failed "
            "FROM schedule_runs"
        )
        last_failure = await self.db.fetchone(
            "SELECT MAX(started_at) AS last_failure_at FROM schedule_runs WHERE status = 'failed'"
        )
        return {
            "items": [self._row_to_run(row) for row in rows],
            "total": int(total_row["total"]) if total_row else 0,
            "limit": limit,
            "offset": offset,
            "summary": {
                "total": int(summary_row["total"]) if summary_row else 0,
                "success": int(summary_row["success"]) if summary_row else 0,
                "failed": int(summary_row["failed"]) if summary_row else 0,
                "last_failure_at": (last_failure or {}).get("last_failure_at") or "",
            },
        }

    async def clear_runs(self, job_id: Optional[int] = None) -> int:
        if job_id is None:
            row = await self.db.fetchone("SELECT COUNT(*) AS total FROM schedule_runs")
            removed = int(row["total"]) if row else 0
            await self.db.execute("DELETE FROM schedule_runs")
        else:
            row = await self.db.fetchone(
                "SELECT COUNT(*) AS total FROM schedule_runs WHERE job_id = ?", (int(job_id),)
            )
            removed = int(row["total"]) if row else 0
            await self.db.execute("DELETE FROM schedule_runs WHERE job_id = ?", (int(job_id),))
        if removed:
            logger.info("已清空计划任务执行历史 %s 条", removed)
        return removed

    # ------------------------------------------------------------------ 备份归档
    def backups_dir(self) -> Path:
        return self.settings.data_dir / "backups"

    def _archive_entries(self) -> list[dict[str, Any]]:
        folder = self.backups_dir()
        if not folder.exists() or not folder.is_dir():
            return []
        entries: list[dict[str, Any]] = []
        for item in folder.iterdir():
            if not item.is_file() or not _BACKUP_NAME_RE.match(item.name):
                continue
            try:
                stat = item.stat()
            except OSError:
                continue
            created = datetime.fromtimestamp(stat.st_mtime).astimezone()
            entries.append(
                {
                    "name": item.name,
                    "size_bytes": stat.st_size,
                    "created_at": _iso(created),
                }
            )
        entries.sort(key=lambda entry: _archive_sort_key(entry["name"]), reverse=True)
        return entries

    async def list_archives(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._archive_entries)

    async def archive_path(self, name: str) -> Path:
        if not _BACKUP_NAME_RE.match(name or ""):
            raise BadRequestError("备份文件名无效")
        root = self.backups_dir().resolve()
        target = (root / name).resolve()
        if root not in target.parents or not target.is_file():
            raise NotFoundError("备份归档不存在")
        return target

    async def delete_archive(self, name: str) -> bool:
        path = await self.archive_path(name)
        await asyncio.to_thread(path.unlink)
        logger.info("已删除备份归档 %s", name)
        return True

    def _unique_backup_name(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = self.backups_dir()
        used: list[int] = []
        if folder.exists():
            for item in folder.iterdir():
                match = _BACKUP_NAME_RE.match(item.name)
                if match and f"{match.group(1)}-{match.group(2)}" == stamp:
                    used.append(int(match.group(3) or 0))
        # 同秒内已有备份的最大序号 + 1，避免轮换删除后复用旧名导致排序错乱
        suffix = max(used) + 1 if used else 0
        tail = f"-{suffix}" if suffix > 0 else ""
        return f"hanime1server-backup-{stamp}{tail}.json"

    def _prune_archives(self, keep: int) -> int:
        entries = self._archive_entries()
        removed = 0
        for entry in entries[max(1, keep) :]:
            try:
                (self.backups_dir() / entry["name"]).unlink()
                removed += 1
            except OSError:
                continue
        return removed

    # ------------------------------------------------------------------ 执行动作
    async def _execute_backup(self, job: dict[str, Any]) -> str:
        if self.backup_service is None:
            raise AppError("备份服务不可用")
        payload = await self.backup_service.build_export(
            include_settings=bool(job["backup_include_settings"])
        )
        content = json.dumps(payload, ensure_ascii=False, indent=2)
        folder = self.backups_dir()
        folder.mkdir(parents=True, exist_ok=True)
        name = self._unique_backup_name()

        def write_archive() -> None:
            with tempfile.TemporaryDirectory(dir=folder) as staging:
                path = Path(staging) / name
                path.write_text(content, encoding="utf-8")
                path.replace(folder / name)

        await asyncio.to_thread(write_archive)
        await self.backup_service.mark_exported()
        keep = max(1, int(job["backup_keep"] or 7))
        removed = await asyncio.to_thread(self._prune_archives, keep)
        counts = payload.get("counts", {})
        message = (
            f"已生成备份 {name}（收藏 {counts.get('favorites', 0)} 条、"
            f"稍后观看 {counts.get('watch_later', 0)} 条、观看历史 {counts.get('history', 0)} 条、"
            f"播放列表 {counts.get('playlists', 0)} 个），保留最近 {keep} 份"
        )
        if removed:
            message += f"，清理旧备份 {removed} 份"
        return message

    async def _execute_health_cleanup(self) -> str:
        if self.maintenance_service is None:
            raise AppError("体检服务不可用")
        result = await self.maintenance_service.cleanup(list(SAFE_CLEANUP_ACTIONS))
        return str(result.get("message") or "体检清理完成")

    async def _execute_cache_cleanup(self) -> str:
        video_counts = self.video_service.clear_cache() if self.video_service is not None else {}
        memory_total = sum(int(value) for value in video_counts.values()) if isinstance(video_counts, dict) else 0
        images = 0
        if self.media_service is not None:
            images = int(await asyncio.to_thread(self.media_service.clear_image_cache))
        return f"已清理 {memory_total + images} 项缓存（内存 {memory_total} 项、图片 {images} 个）"

    async def run_job(self, job_id: int, *, source: str = "manual") -> dict[str, Any]:
        """立即执行任务并写入执行历史；失败时按配置发送 schedule_failed 告警。"""
        async with self._run_lock:
            job = await self.get_job(job_id)
            return await self._run_job(job, source)

    async def _run_job(self, job: dict[str, Any], source: str) -> dict[str, Any]:
        job_id = job["id"]
        source = source if source in VALID_RUN_SOURCES else "manual"
        started = _now()
        started_perf = time.perf_counter()
        success = True
        message = ""
        try:
            if job["action"] == "backup":
                message = await self._execute_backup(job)
            elif job["action"] == "health_cleanup":
                message = await self._execute_health_cleanup()
            elif job["action"] == "cache_cleanup":
                message = await self._execute_cache_cleanup()
            else:
                raise AppError(f"未知的计划任务动作：{job['action']}")
        except AppError as exc:
            success = False
            message = f"执行失败：{exc.detail}"
        except OSError as exc:
            # 文件系统错误只保留原因（如“文件已存在”“权限不足”），避免把服务器绝对路径写进界面与告警
            success = False
            message = f"执行失败：{exc.strerror or str(exc)}"
            logger.exception("计划任务 #%s 执行文件系统异常", job_id)
        except Exception as exc:  # pragma: no cover - 防御性
            success = False
            message = f"执行失败：{exc}"
            logger.exception("计划任务 #%s 执行异常", job_id)
        message = (message or "执行完成")[:500]
        finished = _now()
        duration_ms = max(0, int((time.perf_counter() - started_perf) * 1000))
        status = "success" if success else "failed"
        streak = await self._failure_streak(job_id) + 1 if not success else 0

        async with self.db.transaction():
            run_id = await self.db.insert(
                """
                INSERT INTO schedule_runs
                    (job_id, job_name, action, source, status, message, started_at, finished_at, duration_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    job["name"],
                    job["action"],
                    source,
                    status,
                    message,
                    _iso(started),
                    _iso(finished),
                    duration_ms,
                ),
            )
            next_run = _iso(
                compute_next_run(
                    job["trigger"], job["time"], job["interval_minutes"], now=_now()
                )
            )
            await self.db.execute(
                """
                UPDATE scheduled_jobs SET last_run_at=?, last_status=?, last_message=?,
                    next_run_at=CASE WHEN next_run_at=? THEN ? ELSE next_run_at END, updated_at=? WHERE id=?
                """,
                (_iso(started), status, message, job["next_run_at"], next_run, now_iso(), job_id),
            )
            await self._trim_runs()

        # 失败告警：独立于执行结果，告警通道异常不影响任务状态落库
        if not success:
            alert_sent = False
            alert_detail = "未配置通知服务"
            if self.notifier is not None:
                try:
                    alert_sent, _latency, alert_detail = await self.notifier.notify_schedule_failed(
                        job_id=job_id,
                        job_name=job["name"],
                        action=job["action"],
                        source=source,
                        run_id=run_id,
                        message=message,
                        consecutive_failures=streak,
                    )
                except Exception as exc:  # pragma: no cover - 防御性
                    alert_sent = False
                    alert_detail = f"告警发送异常：{exc}"
                    logger.exception("计划任务 #%s 失败告警发送异常", job_id)
            alert_detail = str(alert_detail or "")[:200]
            await self.db.execute(
                "UPDATE schedule_runs SET alert_sent = ?, alert_detail = ? WHERE id = ?",
                (1 if alert_sent else 0, alert_detail, run_id),
            )

        updated = await self.get_job(job_id)
        run = await self._get_run(run_id)
        logger.info(
            "计划任务 #%s「%s」执行%s（%s · %sms）: %s",
            job_id,
            job["name"],
            "成功" if success else "失败",
            source,
            duration_ms,
            message,
        )
        if not success:
            logger.warning(
                "计划任务 #%s「%s」失败告警%s：%s",
                job_id,
                job["name"],
                "已发送" if run and run["alert_sent"] else "未发送",
                run["alert_detail"] if run else "",
            )
        return {
            "success": success,
            "message": message,
            "job": updated,
            "run": run,
        }

    # ------------------------------------------------------------------ 调度循环
    async def _ensure_next_runs(self) -> None:
        rows = await self.db.fetchall(
            "SELECT id, trigger, time, interval_minutes, next_run_at FROM scheduled_jobs"
        )
        now = _now()
        for row in rows:
            if _parse_dt(row["next_run_at"]) is None:
                next_run = _iso(
                    compute_next_run(
                        row["trigger"], row["time"], int(row["interval_minutes"] or 360), now=now
                    )
                )
                await self.db.execute(
                    "UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (next_run, row["id"])
                )

    async def tick(self) -> int:
        """检查并执行所有到期任务，返回本次执行数量。"""
        now = _now()
        rows = await self.db.fetchall(
            "SELECT id, trigger, time, interval_minutes, next_run_at FROM scheduled_jobs WHERE enabled = 1"
        )
        due: list[tuple[datetime, int]] = []
        for row in rows:
            next_at = _parse_dt(row["next_run_at"])
            if next_at is None:
                next_run = _iso(
                    compute_next_run(
                        row["trigger"], row["time"], int(row["interval_minutes"] or 360), now=now
                    )
                )
                await self.db.execute(
                    "UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?", (next_run, row["id"])
                )
                continue
            if next_at <= now:
                due.append((next_at, int(row["id"])))
        due.sort()
        ran = 0
        for expected, job_id in due:
            async with self._run_lock:
                try:
                    job = await self.get_job(job_id)
                except NotFoundError:
                    continue
                # 等待期间可能已手动运行、停用或改期。
                if not job["enabled"] or _parse_dt(job["next_run_at"]) != expected:
                    continue
                await self._run_job(job, "schedule")
                ran += 1
        return ran

    async def _loop(self) -> None:
        while not self._stopping:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - 防御性
                logger.exception("定时任务调度循环异常")
            await asyncio.sleep(self.tick_seconds)

    async def start(self) -> None:
        self._stopping = False
        await self._ensure_next_runs()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="scheduler")

    async def shutdown(self) -> None:
        self._stopping = True
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
