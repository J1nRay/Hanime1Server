"""备份与迁移服务：导出资料库 / 播放列表 / 设置，导入合并或覆盖，SQLite 快照。"""

from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from app.config import Settings
from app.core.errors import BadRequestError
from app.core.timeutil import now_iso
from app.db.database import Database
from app.schemas.backup import (
    BACKUP_APP,
    BACKUP_VERSION,
    BackupCounts,
    BackupImportRequest,
    BackupImportResult,
)
from app.schemas.playlist import MAX_PLAYLIST_ITEMS
from app.services.library_service import normalize_snapshot

logger = logging.getLogger(__name__)

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_META_LAST_EXPORT = "last_backup_export_at"
_META_LAST_IMPORT = "last_backup_import_at"

# 可随备份迁移的配置项：排除密码、监听地址与路径等本机专属配置
SETTINGS_EXPORT_KEYS: tuple[str, ...] = (
    "base_url",
    "fetch_mode",
    "use_proxy",
    "proxy_url",
    "use_download_proxy",
    "download_proxy_url",
    "cf_bypass_url",
    "cf_keepalive_enabled",
    "cf_keepalive_interval",
    "max_concurrent_downloads",
    "download_speed_limit_kb",
    "speed_schedule_enabled",
    "speed_schedule",
    "download_segments",
    "auto_group_by_series",
    "default_quality",
    "post_download_action",
    "post_download_delay_seconds",
    "webhook_enabled",
    "webhook_url",
    "webhook_format",
    "webhook_events",
    "log_level",
)


def _clean(value: Any, limit: int = 300) -> str:
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _valid_video_id(value: Any) -> str:
    video_id = _clean(value, 65)
    return video_id if _VIDEO_ID_RE.match(video_id) else ""


def _snapshot_from(item: Any) -> dict[str, Any]:
    """把备份条目转成统一快照结构（video_id 已由调用方校验）。"""
    raw = item.model_dump() if hasattr(item, "model_dump") else dict(item)
    return normalize_snapshot(
        {
            "video_id": raw.get("video_id", ""),
            "title": raw.get("title", ""),
            "cover_url": raw.get("cover_url", ""),
            "duration": raw.get("duration", ""),
            "view_count": raw.get("view_count", 0),
            "like_rate": raw.get("like_rate", ""),
        }
    )


class BackupService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # ------------------------------------------------------------------ 概览
    async def _counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for key, table in (
            ("favorites", "favorites"),
            ("watch_later", "watch_later"),
            ("history", "watch_history"),
            ("playlists", "playlists"),
            ("playlist_items", "playlist_items"),
        ):
            rows = await self.db.fetchall(f"SELECT COUNT(*) AS count FROM {table}")
            counts[key] = int(rows[0]["count"]) if rows else 0
        return counts

    async def info(self) -> dict[str, Any]:
        db_size = 0
        try:
            if self.settings.db_path.exists():
                db_size = self.settings.db_path.stat().st_size
        except OSError:
            db_size = 0
        return {
            "version": BACKUP_VERSION,
            "counts": BackupCounts(**await self._counts()),
            "last_export_at": await self.db.get_meta(_META_LAST_EXPORT),
            "last_import_at": await self.db.get_meta(_META_LAST_IMPORT),
            "db_size_bytes": db_size,
            "db_path": str(self.settings.db_path),
        }

    # ------------------------------------------------------------------ 导出
    def _settings_snapshot(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for key in SETTINGS_EXPORT_KEYS:
            value = getattr(self.settings, key, None)
            if isinstance(value, list):
                data[key] = [dict(item) if isinstance(item, dict) else item for item in value]
            else:
                data[key] = value
        return data

    async def build_export(self, include_settings: bool = False) -> dict[str, Any]:
        async with self.db.transaction():
            favorites = await self.db.fetchall(
                "SELECT video_id, snapshot, created_at FROM favorites ORDER BY created_at DESC"
            )
            watch_later = await self.db.fetchall(
                "SELECT video_id, snapshot, created_at FROM watch_later ORDER BY created_at DESC"
            )
            history_rows = await self.db.fetchall("SELECT * FROM watch_history ORDER BY watched_at DESC")
            playlists = await self.db.fetchall(
                "SELECT id, name, description, created_at, updated_at FROM playlists ORDER BY id"
            )
            item_rows = await self.db.fetchall(
                "SELECT playlist_id, video_id, snapshot, added_at FROM playlist_items "
                "ORDER BY playlist_id, position, added_at"
            )

        def export_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                {**json.loads(row["snapshot"]), "video_id": row["video_id"], "added_at": row["created_at"]}
                for row in rows
            ]

        history = []
        for row in history_rows:
            snapshot = json.loads(row["snapshot"])
            history.append(
                {
                    **snapshot,
                    "video_id": row["video_id"],
                    "position": float(row["position"] or 0),
                    "duration_seconds": float(row["duration"] or 0),
                    "finished": bool(row["finished"]),
                    "watched_at": row["watched_at"],
                }
            )

        by_id = {row.pop("id"): row for row in playlists}
        for playlist in playlists:
            playlist["items"] = []
        for item in item_rows:
            playlist = by_id.get(item["playlist_id"])
            if playlist is not None:
                playlist["items"].append(
                    {**json.loads(item["snapshot"]), "video_id": item["video_id"], "added_at": item["added_at"]}
                )
        data: dict[str, Any] = {
            "favorites": export_items(favorites),
            "watch_later": export_items(watch_later),
            "history": history,
            "playlists": playlists,
        }
        if include_settings:
            data["settings"] = self._settings_snapshot()

        counts = {
            "favorites": len(favorites),
            "watch_later": len(watch_later),
            "history": len(history),
            "playlists": len(playlists),
            "playlist_items": sum(len(item["items"]) for item in playlists),
        }
        return {
            "app": BACKUP_APP,
            "version": BACKUP_VERSION,
            "exported_at": now_iso(),
            "counts": counts,
            "data": data,
        }

    async def mark_exported(self) -> None:
        await self.db.set_meta(_META_LAST_EXPORT, now_iso())

    async def export_database_bytes(self) -> bytes:
        """生成 SQLite 一致性快照并返回字节内容（临时文件在返回前清理）。"""
        temp_dir = Path(tempfile.mkdtemp(prefix="h1-backup-"))
        try:
            target = temp_dir / "snapshot.sqlite3"
            await self.db.snapshot_to(target)
            return target.read_bytes()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    # ------------------------------------------------------------------ 导入
    async def import_backup(self, payload: BackupImportRequest) -> BackupImportResult:
        backup = payload.backup
        if backup.app and backup.app.strip().lower() != BACKUP_APP.lower():
            raise BadRequestError("这不是 Hanime1Server 导出的备份文件")
        if backup.version != BACKUP_VERSION:
            raise BadRequestError(
                f"不支持的备份版本：{backup.version}（当前仅支持 v{BACKUP_VERSION}）"
            )

        data = backup.data
        imported = BackupCounts()
        skipped = BackupCounts()
        now = now_iso()

        async with self.db.transaction():
            if payload.mode == "replace":
                for table in ("playlist_items", "playlists", "favorites", "watch_later", "watch_history"):
                    await self.db.execute(f"DELETE FROM {table}")

            # ---- 收藏 ----
            for item in data.favorites:
                video_id = _valid_video_id(item.video_id)
                if not video_id:
                    skipped.favorites += 1
                    continue
                if payload.mode == "merge":
                    existing = await self.db.fetchone(
                        "SELECT 1 AS ok FROM favorites WHERE video_id = ?", (video_id,)
                    )
                    if existing is not None:
                        skipped.favorites += 1
                        continue
                added_at = _clean(item.added_at, 40) or now
                await self.db.execute(
                    "INSERT OR REPLACE INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
                    (video_id, json.dumps(_snapshot_from(item), ensure_ascii=False), added_at),
                )
                imported.favorites += 1

            # ---- 稍后观看 ----
            for item in data.watch_later:
                video_id = _valid_video_id(item.video_id)
                if not video_id:
                    skipped.watch_later += 1
                    continue
                if payload.mode == "merge":
                    existing = await self.db.fetchone(
                        "SELECT 1 AS ok FROM watch_later WHERE video_id = ?", (video_id,)
                    )
                    if existing is not None:
                        skipped.watch_later += 1
                        continue
                added_at = _clean(item.added_at, 40) or now
                await self.db.execute(
                    "INSERT OR REPLACE INTO watch_later (video_id, snapshot, created_at) VALUES (?, ?, ?)",
                    (video_id, json.dumps(_snapshot_from(item), ensure_ascii=False), added_at),
                )
                imported.watch_later += 1

            # ---- 观看历史 ----
            for item in data.history:
                video_id = _valid_video_id(item.video_id)
                if not video_id:
                    skipped.history += 1
                    continue
                if payload.mode == "merge":
                    existing = await self.db.fetchone(
                        "SELECT 1 AS ok FROM watch_history WHERE video_id = ?", (video_id,)
                    )
                    if existing is not None:
                        skipped.history += 1
                        continue
                position = max(0.0, float(item.position or 0))
                duration = max(0.0, float(item.duration_seconds or 0))
                finished = bool(item.finished)
                if finished:
                    position = 0.0
                elif duration > 0:
                    position = min(position, duration)
                watched_at = _clean(item.watched_at, 40) or now
                await self.db.execute(
                    "INSERT OR REPLACE INTO watch_history "
                    "(video_id, snapshot, position, duration, finished, watched_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        video_id,
                        json.dumps(_snapshot_from(item), ensure_ascii=False),
                        position,
                        duration,
                        1 if finished else 0,
                        watched_at,
                    ),
                )
                imported.history += 1

            # ---- 播放列表 ----
            for playlist in data.playlists:
                name = _clean(playlist.name, 60)
                if not name:
                    skipped.playlists += 1
                    skipped.playlist_items += len(playlist.items)
                    continue

                playlist_id: int | None = None
                if payload.mode == "merge":
                    existing = await self.db.fetchone(
                        "SELECT id FROM playlists WHERE name = ? ORDER BY id ASC LIMIT 1", (name,)
                    )
                    if existing is not None:
                        playlist_id = int(existing["id"])
                        skipped.playlists += 1

                if playlist_id is None:
                    created_at = _clean(playlist.created_at, 40) or now
                    updated_at = _clean(playlist.updated_at, 40) or created_at
                    playlist_id = await self.db.insert(
                        "INSERT INTO playlists (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                        (name, _clean(playlist.description, 200), created_at, updated_at),
                    )
                    imported.playlists += 1

                rows = await self.db.fetchall(
                    "SELECT video_id, position FROM playlist_items WHERE playlist_id = ?",
                    (playlist_id,),
                )
                existing_ids = {row["video_id"] for row in rows}
                next_position = max((int(row["position"]) for row in rows), default=-1) + 1
                added_any = False
                for item in playlist.items:
                    video_id = _valid_video_id(item.video_id)
                    if not video_id or video_id in existing_ids or len(existing_ids) >= MAX_PLAYLIST_ITEMS:
                        skipped.playlist_items += 1
                        continue
                    await self.db.execute(
                        "INSERT INTO playlist_items (playlist_id, video_id, snapshot, position, added_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (
                            playlist_id,
                            video_id,
                            json.dumps(_snapshot_from(item), ensure_ascii=False),
                            next_position,
                            _clean(item.added_at, 40) or now,
                        ),
                    )
                    existing_ids.add(video_id)
                    next_position += 1
                    imported.playlist_items += 1
                    added_any = True
                if added_any:
                    await self.db.execute(
                        "UPDATE playlists SET updated_at = ? WHERE id = ?", (now, playlist_id)
                    )

            await self.db.set_meta(_META_LAST_IMPORT, now_iso())
        message = self._format_message(payload.mode, imported, skipped)
        logger.info(
            "备份导入完成（%s）：导入 %s，跳过 %s",
            payload.mode,
            imported.model_dump(),
            skipped.model_dump(),
        )
        return BackupImportResult(
            success=True,
            mode=payload.mode,
            message=message,
            imported=imported,
            skipped=skipped,
        )

    @staticmethod
    def _format_message(mode: str, imported: BackupCounts, skipped: BackupCounts) -> str:
        label = "覆盖导入" if mode == "replace" else "合并导入"
        message = (
            f"{label}完成：收藏 {imported.favorites} 条、稍后观看 {imported.watch_later} 条、"
            f"观看历史 {imported.history} 条、播放列表 {imported.playlists} 个"
            f"（共 {imported.playlist_items} 部作品）"
        )
        if skipped.total > 0:
            message += f"，跳过 {skipped.total} 项（已存在或无效）"
        return message
