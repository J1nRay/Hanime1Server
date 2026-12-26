"""数据体检与清理服务。

体检只读扫描数据库、下载目录与图片缓存：
- 失效下载记录：状态为 completed 但本地文件不存在的任务记录
- 临时残留文件：下载目录中的 .tmp / .part / .crdownload / .download 文件
- 未关联文件：下载目录中不被任何下载任务记录引用的文件（可能含手动放入的视频，需显式清理）
- 孤儿合集条目：playlist_id 已不存在的 playlist_items
- 损坏的资料库记录：snapshot 不是合法 JSON 或 video_id 不匹配
- 未引用的图片缓存：资料库 / 合集快照不再引用的图片缓存文件

清理按动作显式执行，安全动作不会删除任何已下载视频文件。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

from app.config import Settings
from app.db.database import Database
from app.schemas.maintenance import (
    MaintenanceCleanupResult,
    MaintenanceCounts,
    MaintenanceRemoved,
    MaintenanceReport,
    MaintenanceSample,
    MaintenanceSamples,
)
from app.core.timeutil import now_iso

logger = logging.getLogger(__name__)

_TEMP_SUFFIXES = {".tmp", ".part", ".crdownload", ".download"}
_MAX_SAMPLES = 8
_META_LAST_CLEANUP = "last_cleanup_at"
_SNAPSHOT_TABLES = ("favorites", "watch_later", "watch_history")


def _norm_rel(filename: str) -> str:
    return str(filename or "").replace("\\", "/").strip().lstrip("./")


def _safe_join(root: Path, filename: str) -> Optional[Path]:
    """把相对文件名安全解析到下载目录内；越界或非法路径返回 None。"""
    if not filename:
        return None
    try:
        base = root.resolve()
        target = (base / filename).resolve()
    except OSError:
        return None
    if target == base or base not in target.parents:
        return None
    return target


def format_bytes(value: int) -> str:
    amount = max(0, int(value or 0))
    if amount < 1024:
        return f"{amount} B"
    units = ["KB", "MB", "GB", "TB"]
    size = float(amount)
    index = -1
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    if size >= 100:
        return f"{size:.0f} {units[index]}"
    return f"{size:.1f} {units[index]}"


def _scan_download_dir(root: Path, referenced: set[str]) -> dict[str, Any]:
    """扫描下载目录：分类临时文件 / 未关联文件 / 已引用文件，并统计占用。"""
    temp: list[dict[str, Any]] = []
    orphan: list[dict[str, Any]] = []
    referenced_files: set[str] = set()
    file_count = 0
    total_bytes = 0

    if root.exists():
        for current, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [name for name in dirs if not (Path(current) / name).is_symlink()]
            for name in files:
                full = Path(current) / name
                try:
                    if full.is_symlink() or not full.is_file():
                        continue
                    size = full.stat().st_size
                except OSError:
                    continue
                file_count += 1
                total_bytes += size
                rel = _norm_rel(full.relative_to(root).as_posix())
                if rel in referenced:
                    referenced_files.add(rel)
                elif full.suffix.lower() in _TEMP_SUFFIXES:
                    temp.append({"path": full, "name": rel, "size": size})
                else:
                    orphan.append({"path": full, "name": rel, "size": size})

    temp.sort(key=lambda item: item["name"])
    orphan.sort(key=lambda item: item["name"])
    return {
        "temp": temp,
        "orphan": orphan,
        "referenced_files": referenced_files,
        "file_count": file_count,
        "total_bytes": total_bytes,
    }


def _scan_image_cache(cache_dir: Path, cover_urls: set[str]) -> dict[str, Any]:
    """统计图片缓存并找出未被资料库快照引用的缓存文件。"""
    referenced_keys = {
        hashlib.sha1(url.encode("utf-8")).hexdigest() for url in cover_urls if url
    }
    files: list[dict[str, Any]] = []
    total_bytes = 0
    if cache_dir.exists():
        for item in cache_dir.iterdir():
            try:
                if not item.is_file():
                    continue
                size = item.stat().st_size
            except OSError:
                continue
            files.append({"path": item, "name": item.name, "size": size})
            total_bytes += size

    unused = [entry for entry in files if Path(entry["name"]).stem not in referenced_keys]
    unused.sort(key=lambda item: item["name"])
    return {
        "files": files,
        "unused": unused,
        "total_bytes": total_bytes,
    }


def _remove_empty_dirs(root: Path) -> None:
    """删除下载目录内已清空的子目录（不删除根目录本身）。"""
    try:
        base = root.resolve()
    except OSError:
        return
    if not base.exists():
        return
    for current, dirs, files in os.walk(base, topdown=False, followlinks=False):
        path = Path(current)
        if path == base:
            continue
        try:
            if not any(path.iterdir()):
                path.rmdir()
        except OSError:
            continue


class MaintenanceService:
    def __init__(self, settings: Settings, db: Database, download_manager: Any = None) -> None:
        self.settings = settings
        self.db = db
        self.download_manager = download_manager

    # ------------------------------------------------------------------ 体检
    async def _inspect(self) -> dict[str, Any]:
        root = self.settings.download_dir
        rows = await self.db.fetchall(
            "SELECT video_id, title, filename, status, download_root FROM downloads"
        )
        referenced: set[str] = set()
        for row in rows:
            if row["filename"] and Path(row["download_root"] or root) == root:
                referenced.add(_norm_rel(row["filename"]))
        # 运行中任务的文件名可能尚未落库（刚启动执行），从内存快照补全
        if self.download_manager is not None:
            try:
                for item in self.download_manager.snapshot():
                    filename = item.get("filename") if isinstance(item, dict) else ""
                    if filename:
                        referenced.add(_norm_rel(filename))
            except Exception:  # pragma: no cover - 防御性
                logger.debug("读取下载任务快照失败", exc_info=True)

        completed = [row for row in rows if row["status"] == "completed"]
        missing: list[dict[str, Any]] = []
        for row in completed:
            filename = row["filename"] or ""
            target = _safe_join(Path(row["download_root"] or root), filename)
            if target is None or not target.is_file():
                missing.append(
                    {
                        "video_id": row["video_id"],
                        "name": filename or row["video_id"],
                        "title": row["title"] or row["video_id"],
                    }
                )

        fs = await asyncio.to_thread(_scan_download_dir, root, referenced)

        broken, cover_urls = await self._scan_snapshots()
        orphan_playlist_items = await self._count_orphan_playlist_items()
        cache = await asyncio.to_thread(_scan_image_cache, self.settings.image_cache_dir, cover_urls)

        db_size = 0
        try:
            if self.settings.db_path.exists():
                db_size = self.settings.db_path.stat().st_size
        except OSError:
            db_size = 0

        last_cleanup = await self.db.get_meta(_META_LAST_CLEANUP)

        counts = MaintenanceCounts(
            downloads_total=len(rows),
            downloads_completed=len(completed),
            missing_download_records=len(missing),
            temp_files=len(fs["temp"]),
            temp_bytes=sum(item["size"] for item in fs["temp"]),
            orphan_files=len(fs["orphan"]),
            orphan_bytes=sum(item["size"] for item in fs["orphan"]),
            orphan_playlist_items=orphan_playlist_items,
            broken_records=len(broken),
            unused_image_cache=len(cache["unused"]),
            unused_image_bytes=sum(item["size"] for item in cache["unused"]),
            image_cache_files=len(cache["files"]),
            image_cache_bytes=cache["total_bytes"],
            download_files=fs["file_count"],
            download_dir_bytes=fs["total_bytes"],
            db_size_bytes=db_size,
        )
        issue_count = (
            counts.missing_download_records
            + counts.temp_files
            + counts.orphan_files
            + counts.orphan_playlist_items
            + counts.broken_records
        )
        reclaimable = counts.temp_bytes + counts.orphan_bytes + counts.unused_image_bytes
        samples = MaintenanceSamples(
            missing_downloads=[
                MaintenanceSample(name=item["name"], detail=item["title"])
                for item in missing[:_MAX_SAMPLES]
            ],
            temp_files=[
                MaintenanceSample(name=item["name"], size_bytes=item["size"])
                for item in fs["temp"][:_MAX_SAMPLES]
            ],
            orphan_files=[
                MaintenanceSample(name=item["name"], size_bytes=item["size"])
                for item in fs["orphan"][:_MAX_SAMPLES]
            ],
            unused_images=[
                MaintenanceSample(name=item["name"], size_bytes=item["size"])
                for item in cache["unused"][:_MAX_SAMPLES]
            ],
            broken_records=[
                MaintenanceSample(name=item["sample"]["name"], detail=item["sample"]["detail"])
                for item in broken[:_MAX_SAMPLES]
            ],
        )
        report = MaintenanceReport(
            checked_at=now_iso(),
            healthy=issue_count == 0,
            issue_count=issue_count,
            reclaimable_bytes=reclaimable,
            last_cleanup_at=last_cleanup,
            counts=counts,
            samples=samples,
        )
        return {
            "report": report,
            "missing": missing,
            "fs": fs,
            "cache": cache,
            "broken": broken,
        }

    async def _scan_snapshots(self) -> tuple[list[dict[str, Any]], set[str]]:
        broken: list[dict[str, Any]] = []
        covers: set[str] = set()
        for table in _SNAPSHOT_TABLES:
            rows = await self.db.fetchall(f"SELECT video_id, snapshot FROM {table}")
            for row in rows:
                video_id = row["video_id"]
                try:
                    snapshot = json.loads(row["snapshot"])
                except (TypeError, ValueError):
                    snapshot = None
                if not isinstance(snapshot, dict) or not video_id or snapshot.get("video_id") != video_id:
                    broken.append(
                        {
                            "table": table,
                            "key": {"video_id": video_id},
                            "sample": {"name": f"{table} · {video_id}", "detail": "快照损坏"},
                        }
                    )
                    continue
                cover = snapshot.get("cover_url")
                if isinstance(cover, str) and cover:
                    covers.add(cover)

        rows = await self.db.fetchall("SELECT playlist_id, video_id, snapshot FROM playlist_items")
        for row in rows:
            playlist_id = int(row["playlist_id"])
            video_id = row["video_id"]
            try:
                snapshot = json.loads(row["snapshot"])
            except (TypeError, ValueError):
                snapshot = None
            if not isinstance(snapshot, dict) or not video_id or snapshot.get("video_id") != video_id:
                broken.append(
                    {
                        "table": "playlist_items",
                        "key": {"playlist_id": playlist_id, "video_id": video_id},
                        "sample": {"name": f"playlist_items · {playlist_id} · {video_id}", "detail": "快照损坏"},
                    }
                )
                continue
            cover = snapshot.get("cover_url")
            if isinstance(cover, str) and cover:
                covers.add(cover)
        return broken, covers

    async def _count_orphan_playlist_items(self) -> int:
        rows = await self.db.fetchall(
            "SELECT COUNT(*) AS count FROM playlist_items "
            "WHERE playlist_id NOT IN (SELECT id FROM playlists)"
        )
        return int(rows[0]["count"]) if rows else 0

    async def report(self) -> dict[str, Any]:
        inspected = await self._inspect()
        return inspected["report"].model_dump()

    # ------------------------------------------------------------------ 清理
    async def cleanup(self, actions: list[str]) -> dict[str, Any]:
        selected = set(actions)
        inspected = await self._inspect()
        removed = MaintenanceRemoved()
        freed_bytes = 0

        if "missing_download_records" in selected:
            for item in inspected["missing"]:
                video_id = item["video_id"]
                manager = self.download_manager
                record = manager.get(video_id) if manager is not None else None
                if record is not None:
                    path = manager.file_path(video_id)
                    if record.status != "completed" or (path and path.exists()):
                        continue
                    ok, _message = await manager.delete(video_id)
                    if ok:
                        removed.missing_download_records += 1
                    continue
                row = await self.db.fetchone(
                    "SELECT 1 AS ok FROM downloads WHERE video_id = ? AND status = 'completed'",
                    (video_id,),
                )
                if row is not None:
                    await self.db.execute(
                        "DELETE FROM downloads WHERE video_id = ? AND status = 'completed'",
                        (video_id,),
                    )
                    removed.missing_download_records += 1

        # 文件扫描在线程中进行，扫描期间可能已启动新任务。
        active = set()
        if self.download_manager is not None and selected.intersection({"temp_files", "orphan_files"}):
            active = {_norm_rel(item["filename"]) for item in self.download_manager.snapshot() if item.get("filename")}

        if "temp_files" in selected:
            for item in inspected["fs"]["temp"]:
                if item["name"] in active:
                    continue
                path: Path = item["path"]
                try:
                    if path.exists():
                        path.unlink()
                        removed.temp_files += 1
                        freed_bytes += int(item["size"])
                except OSError as exc:
                    logger.warning("删除临时文件失败 %s: %s", item["name"], exc)

        if "orphan_files" in selected:
            root = self.settings.download_dir
            for item in inspected["fs"]["orphan"]:
                if item["name"] in active:
                    continue
                path: Path = item["path"]
                try:
                    if path.exists():
                        path.unlink()
                        removed.orphan_files += 1
                        freed_bytes += int(item["size"])
                except OSError as exc:
                    logger.warning("删除未关联文件失败 %s: %s", item["name"], exc)
            if removed.orphan_files:
                await asyncio.to_thread(_remove_empty_dirs, root)

        if "unused_image_cache" in selected:
            for item in inspected["cache"]["unused"]:
                path: Path = item["path"]
                try:
                    if path.exists():
                        path.unlink()
                        removed.unused_image_cache += 1
                        freed_bytes += int(item["size"])
                except OSError as exc:
                    logger.warning("删除图片缓存失败 %s: %s", item["name"], exc)

        if "orphan_playlist_items" in selected:
            rows = await self.db.fetchall(
                "SELECT COUNT(*) AS count FROM playlist_items "
                "WHERE playlist_id NOT IN (SELECT id FROM playlists)"
            )
            count = int(rows[0]["count"]) if rows else 0
            if count:
                await self.db.execute(
                    "DELETE FROM playlist_items WHERE playlist_id NOT IN (SELECT id FROM playlists)"
                )
                removed.orphan_playlist_items += count

        if "broken_records" in selected:
            # 重新扫描一次，避免与刚删除的孤儿合集条目重叠
            broken, _covers = await self._scan_snapshots()
            for entry in broken:
                table = entry["table"]
                key = entry["key"]
                if table == "playlist_items":
                    await self.db.execute(
                        "DELETE FROM playlist_items WHERE playlist_id = ? AND video_id = ?",
                        (key["playlist_id"], key["video_id"]),
                    )
                else:
                    await self.db.execute(
                        f"DELETE FROM {table} WHERE video_id = ?", (key["video_id"],)
                    )
                removed.broken_records += 1

        await self.db.set_meta(_META_LAST_CLEANUP, now_iso())
        refreshed = await self._inspect()
        report = refreshed["report"]

        total_removed = sum(removed.model_dump().values())
        if total_removed == 0:
            message = "没有需要清理的项目"
        else:
            message = (
                f"清理完成：失效下载记录 {removed.missing_download_records} 条、"
                f"临时文件 {removed.temp_files} 个、未关联文件 {removed.orphan_files} 个、"
                f"未引用图片缓存 {removed.unused_image_cache} 个、"
                f"孤儿合集条目 {removed.orphan_playlist_items} 条、"
                f"损坏记录 {removed.broken_records} 条，释放 {format_bytes(freed_bytes)}"
            )
        logger.info(
            "数据体检清理完成: removed=%s freed=%s", removed.model_dump(), freed_bytes
        )
        return MaintenanceCleanupResult(
            success=True,
            message=message,
            removed=removed,
            freed_bytes=freed_bytes,
            report=report,
        ).model_dump()
