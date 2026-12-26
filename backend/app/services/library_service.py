"""资料库服务：收藏、稍后观看、观看历史。"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app.core.timeutil import now_iso
from app.db.database import Database
from app.schemas.library import HistoryUpdate, VideoSnapshot

logger = logging.getLogger(__name__)

_SNAPSHOT_FIELDS = ("video_id", "title", "cover_url", "duration", "view_count", "like_rate")


def normalize_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    """只保留快照需要的字段并做类型收敛。"""
    payload = {key: raw.get(key) for key in _SNAPSHOT_FIELDS if key in raw}
    payload.setdefault("video_id", raw.get("video_id", ""))
    payload.setdefault("title", "")
    payload.setdefault("cover_url", "")
    payload.setdefault("duration", "")
    payload.setdefault("view_count", 0)
    payload.setdefault("like_rate", "")
    data = VideoSnapshot(**payload).model_dump()
    data["view_count"] = int(data.get("view_count") or 0)
    return data


class LibraryService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ 收藏
    async def list_favorites(self) -> list[dict[str, Any]]:
        rows = await self.db.fetchall(
            "SELECT snapshot, created_at FROM favorites ORDER BY created_at DESC"
        )
        items = []
        for row in rows:
            snapshot = json.loads(row["snapshot"])
            snapshot["added_at"] = row["created_at"]
            items.append(snapshot)
        return items

    async def add_favorite(self, raw: dict[str, Any]) -> dict[str, Any]:
        snapshot = normalize_snapshot(raw)
        video_id = snapshot["video_id"]
        await self.db.execute(
            """
            INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET snapshot = excluded.snapshot
            """,
            (video_id, json.dumps(snapshot, ensure_ascii=False), now_iso()),
        )
        return await self.get_favorite(video_id) or {**snapshot, "added_at": now_iso()}

    async def get_favorite(self, video_id: str) -> Optional[dict[str, Any]]:
        row = await self.db.fetchone(
            "SELECT snapshot, created_at FROM favorites WHERE video_id = ?", (video_id,)
        )
        if row is None:
            return None
        return {**json.loads(row["snapshot"]), "added_at": row["created_at"]}

    async def remove_favorite(self, video_id: str) -> bool:
        exists = await self.get_favorite(video_id)
        await self.db.execute("DELETE FROM favorites WHERE video_id = ?", (video_id,))
        return exists is not None

    # ------------------------------------------------------------------ 稍后观看
    async def list_watch_later(self) -> list[dict[str, Any]]:
        rows = await self.db.fetchall(
            """
            SELECT w.snapshot, w.created_at, h.position, h.duration, h.finished
            FROM watch_later w LEFT JOIN watch_history h ON h.video_id = w.video_id
            ORDER BY w.created_at DESC, w.rowid DESC
            """
        )
        return [
            {
                **json.loads(row["snapshot"]),
                "added_at": row["created_at"],
                "watch_position": row["position"] or 0,
                "watch_duration": row["duration"] or 0,
                "watch_finished": bool(row["finished"]),
            }
            for row in rows
        ]

    async def add_watch_later(self, raw: dict[str, Any]) -> dict[str, Any]:
        snapshot = normalize_snapshot(raw)
        video_id = snapshot["video_id"]
        await self.db.execute(
            """
            INSERT INTO watch_later (video_id, snapshot, created_at) VALUES (?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET snapshot = excluded.snapshot
            """,
            (video_id, json.dumps(snapshot, ensure_ascii=False), now_iso()),
        )
        return await self.get_watch_later(video_id) or {**snapshot, "added_at": now_iso()}

    async def get_watch_later(self, video_id: str) -> Optional[dict[str, Any]]:
        row = await self.db.fetchone(
            "SELECT snapshot, created_at FROM watch_later WHERE video_id = ?", (video_id,)
        )
        if row is None:
            return None
        return {**json.loads(row["snapshot"]), "added_at": row["created_at"]}

    async def remove_watch_later(self, video_id: str) -> bool:
        exists = await self.get_watch_later(video_id)
        await self.db.execute("DELETE FROM watch_later WHERE video_id = ?", (video_id,))
        return exists is not None

    # ------------------------------------------------------------------ 观看历史
    @staticmethod
    def _row_to_history(row: dict[str, Any]) -> dict[str, Any]:
        snapshot = json.loads(row["snapshot"])
        return {
            **snapshot,
            "video_id": row["video_id"],
            "position": float(row["position"] or 0),
            "duration_seconds": float(row["duration"] or 0),
            "finished": bool(row["finished"]),
            "watched_at": row["watched_at"],
        }

    async def list_history(self) -> list[dict[str, Any]]:
        rows = await self.db.fetchall(
            "SELECT * FROM watch_history ORDER BY watched_at DESC"
        )
        return [self._row_to_history(row) for row in rows]

    async def get_history(self, video_id: str) -> Optional[dict[str, Any]]:
        row = await self.db.fetchone(
            "SELECT * FROM watch_history WHERE video_id = ?", (video_id,)
        )
        return self._row_to_history(row) if row is not None else None

    async def get_history_many(self, video_ids: list[str]) -> list[dict[str, Any]]:
        """按传入 ID 批量查询观看历史（自动去重、忽略空值），只返回有记录的条目。"""
        ids: list[str] = []
        seen: set[str] = set()
        for raw in video_ids:
            video_id = (raw or "").strip()
            if video_id and video_id not in seen:
                seen.add(video_id)
                ids.append(video_id)
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        rows = await self.db.fetchall(
            f"SELECT * FROM watch_history WHERE video_id IN ({placeholders})", ids
        )
        return [self._row_to_history(row) for row in rows]

    async def record_progress(
        self, video_id: str, update: HistoryUpdate, snapshot: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        """写入/更新观看进度。snapshot 中未提供的字段沿用已有记录。"""
        existing = await self.get_history(video_id)
        # 首次记录进度且未带快照信息时，尝试复用收藏 / 稍后观看中的视频信息
        base: dict[str, Any] = existing or snapshot or await self.get_favorite(video_id) or await self.get_watch_later(video_id) or {}
        base_duration = base.get("duration", "")
        merged: dict[str, Any] = {
            "video_id": video_id,
            "title": base.get("title", ""),
            "cover_url": base.get("cover_url", ""),
            "duration": base_duration if isinstance(base_duration, str) else "",
            "view_count": base.get("view_count", 0),
            "like_rate": base.get("like_rate", ""),
        }
        if snapshot:
            for key in _SNAPSHOT_FIELDS:
                value = snapshot.get(key)
                if value not in (None, ""):
                    merged[key] = value
        if update.title:
            merged["title"] = update.title
        if update.cover_url:
            merged["cover_url"] = update.cover_url
        if update.duration_text:
            merged["duration"] = update.duration_text

        position = max(0.0, float(update.position or 0))
        duration = max(0.0, float(update.duration or 0))
        finished = bool(update.finished) or (duration > 0 and position >= duration - 3)
        if finished:
            position = 0.0

        await self.db.execute(
            """
            INSERT INTO watch_history (video_id, snapshot, position, duration, finished, watched_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                snapshot = excluded.snapshot,
                position = excluded.position,
                duration = excluded.duration,
                finished = excluded.finished,
                watched_at = excluded.watched_at
            """,
            (
                video_id,
                json.dumps(normalize_snapshot(merged), ensure_ascii=False),
                position,
                duration,
                1 if finished else 0,
                now_iso(),
            ),
        )
        return await self.get_history(video_id) or {}

    async def remove_history(self, video_id: str) -> bool:
        exists = await self.get_history(video_id)
        await self.db.execute("DELETE FROM watch_history WHERE video_id = ?", (video_id,))
        return exists is not None

    async def remove_history_many(self, video_ids: list[str]) -> int:
        """批量删除观看历史，返回实际删除条数。"""
        ids: list[str] = []
        for raw in video_ids:
            video_id = (raw or "").strip()
            if video_id and video_id not in ids:
                ids.append(video_id)
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        row = await self.db.fetchone(
            f"SELECT COUNT(*) AS count FROM watch_history WHERE video_id IN ({placeholders})", ids
        )
        count = int(row["count"]) if row else 0
        await self.db.execute(f"DELETE FROM watch_history WHERE video_id IN ({placeholders})", ids)
        return count

    async def clear_history(self) -> int:
        rows = await self.db.fetchall("SELECT COUNT(*) AS count FROM watch_history")
        count = int(rows[0]["count"]) if rows else 0
        await self.db.execute("DELETE FROM watch_history")
        return count

    # ------------------------------------------------------------------ 聚合状态
    async def status(self, video_id: str) -> dict[str, Any]:
        favorite = await self.get_favorite(video_id)
        watch_later = await self.get_watch_later(video_id)
        history = await self.get_history(video_id)
        return {
            "favorited": favorite is not None,
            "watch_later": watch_later is not None,
            "history": history,
        }
