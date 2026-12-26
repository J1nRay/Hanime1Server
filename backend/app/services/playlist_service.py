"""播放列表（自定义合集）服务：合集 CRUD、条目增删、排序。"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.core.errors import BadRequestError, NotFoundError
from app.core.timeutil import now_iso
from app.db.database import Database
from app.schemas.playlist import MAX_PLAYLIST_ITEMS
from app.services.library_service import normalize_snapshot


class PlaylistService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ 查询
    async def list_summaries(self) -> list[dict[str, Any]]:
        # 借助 (playlist_id, position) 索引，每个合集只读取前四条快照。
        rows = await self.db.fetchall(
            """
            SELECT p.id, p.name, p.description, p.created_at, p.updated_at, i.snapshot,
                   (SELECT COUNT(*) FROM playlist_items WHERE playlist_id = p.id) AS item_count
            FROM playlists p
            LEFT JOIN playlist_items i ON i.rowid IN (
                SELECT rowid FROM playlist_items WHERE playlist_id = p.id
                ORDER BY position LIMIT 4
            )
            ORDER BY p.updated_at DESC, p.id DESC, i.position
            """
        )
        summaries: dict[int, dict[str, Any]] = {}
        for row in rows:
            snapshot = row.pop("snapshot")
            summary = summaries.setdefault(row["id"], {**row, "covers": []})
            if snapshot:
                cover = json.loads(snapshot).get("cover_url")
                if cover:
                    summary["covers"].append(cover)
        return list(summaries.values())

    async def get_detail(self, playlist_id: int) -> dict[str, Any]:
        row = await self._require_playlist(playlist_id)
        rows = await self.db.fetchall(
            "SELECT i.video_id, i.snapshot, i.position, i.added_at, "
            "h.position AS watch_position, h.duration AS watch_duration, h.finished AS watch_finished "
            "FROM playlist_items i "
            "LEFT JOIN watch_history h ON h.video_id = i.video_id "
            "WHERE i.playlist_id = ? ORDER BY i.position ASC, i.added_at ASC",
            (playlist_id,),
        )
        items: list[dict[str, Any]] = []
        for item in rows:
            snapshot = json.loads(item["snapshot"])
            items.append(
                {
                    **snapshot,
                    "video_id": item["video_id"],
                    "position": int(item["position"]),
                    "added_at": item["added_at"],
                    "watch_position": float(item["watch_position"] or 0),
                    "watch_duration": float(item["watch_duration"] or 0),
                    "watch_finished": bool(item["watch_finished"]),
                }
            )
        covers = [item["cover_url"] for item in items if item.get("cover_url")][:4]
        return {
            "id": int(row["id"]),
            "name": row["name"],
            "description": row["description"],
            "item_count": len(items),
            "covers": covers,
            "items": items,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ------------------------------------------------------------------ 合集增删改
    async def create(self, name: str, description: str = "") -> dict[str, Any]:
        clean_name = (name or "").strip()[:60]
        if not clean_name:
            raise BadRequestError("播放列表名称不能为空")
        now = now_iso()
        playlist_id = await self.db.insert(
            "INSERT INTO playlists (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (clean_name, (description or "").strip()[:200], now, now),
        )
        return await self.get_detail(playlist_id)

    async def update(
        self, playlist_id: int, name: Optional[str] = None, description: Optional[str] = None
    ) -> dict[str, Any]:
        await self._require_playlist(playlist_id)
        assignments: list[str] = []
        params: list[Any] = []
        if name is not None:
            clean_name = name.strip()[:60]
            if not clean_name:
                raise BadRequestError("播放列表名称不能为空")
            assignments.append("name = ?")
            params.append(clean_name)
        if description is not None:
            assignments.append("description = ?")
            params.append(description.strip()[:200])
        if assignments:
            assignments.append("updated_at = ?")
            params.append(now_iso())
            params.append(playlist_id)
            await self.db.execute(f"UPDATE playlists SET {', '.join(assignments)} WHERE id = ?", params)
        return await self.get_detail(playlist_id)

    async def delete(self, playlist_id: int) -> bool:
        async with self.db.transaction():
            await self._require_playlist(playlist_id)
            await self.db.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
            await self.db.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
        return True

    # ------------------------------------------------------------------ 条目操作
    async def add_item(self, playlist_id: int, raw: dict[str, Any]) -> dict[str, Any]:
        async with self.db.transaction():
            await self._require_playlist(playlist_id)
            snapshot = normalize_snapshot(raw)
            video_id = snapshot["video_id"]
            if not video_id:
                raise BadRequestError("缺少视频 ID")
            existing = await self.db.fetchone(
                "SELECT position FROM playlist_items WHERE playlist_id = ? AND video_id = ?",
                (playlist_id, video_id),
            )
            if existing is None:
                count_row = await self.db.fetchone(
                    "SELECT COUNT(*) AS count FROM playlist_items WHERE playlist_id = ?", (playlist_id,)
                )
                if int(count_row["count"] if count_row else 0) >= MAX_PLAYLIST_ITEMS:
                    raise BadRequestError(f"单个播放列表最多 {MAX_PLAYLIST_ITEMS} 部作品")
                await self.db.execute(
                    "INSERT INTO playlist_items (playlist_id, video_id, snapshot, position, added_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (playlist_id, video_id, json.dumps(snapshot, ensure_ascii=False), int(count_row["count"]), now_iso()),
                )
            else:
                # 已存在：仅刷新快照信息，保持原有位置
                await self.db.execute(
                    "UPDATE playlist_items SET snapshot = ? WHERE playlist_id = ? AND video_id = ?",
                    (json.dumps(snapshot, ensure_ascii=False), playlist_id, video_id),
                )
            await self._touch(playlist_id)
        return await self.get_detail(playlist_id)

    async def remove_item(self, playlist_id: int, video_id: str) -> dict[str, Any]:
        async with self.db.transaction():
            await self._require_playlist(playlist_id)
            await self.db.execute(
                "DELETE FROM playlist_items WHERE playlist_id = ? AND video_id = ?", (playlist_id, video_id)
            )
            await self._renumber(playlist_id)
            await self._touch(playlist_id)
        return await self.get_detail(playlist_id)

    async def reorder(self, playlist_id: int, video_ids: list[str]) -> dict[str, Any]:
        """按传入顺序重排；未列出的旧条目保持相对顺序追加在末尾。"""
        async with self.db.transaction():
            await self._require_playlist(playlist_id)
            await self._renumber(playlist_id, video_ids)
            await self._touch(playlist_id)
        return await self.get_detail(playlist_id)

    # ------------------------------------------------------------------ 内部工具
    async def _require_playlist(self, playlist_id: int) -> dict[str, Any]:
        row = await self.db.fetchone("SELECT * FROM playlists WHERE id = ?", (playlist_id,))
        if row is None:
            raise NotFoundError("播放列表不存在")
        return row

    async def _touch(self, playlist_id: int) -> None:
        await self.db.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now_iso(), playlist_id))

    async def _renumber(self, playlist_id: int, requested: list[str] | None = None) -> None:
        rows = await self.db.fetchall(
            "SELECT video_id FROM playlist_items WHERE playlist_id = ? ORDER BY position ASC, added_at ASC",
            (playlist_id,),
        )
        if not rows:
            return
        current = dict.fromkeys(row["video_id"] for row in rows)
        ordered = dict.fromkeys(vid for vid in (requested or []) if vid in current)
        ordered.update(current)
        await self.db.executemany(
            "UPDATE playlist_items SET position = ? WHERE playlist_id = ? AND video_id = ?",
            [(index, playlist_id, vid) for index, vid in enumerate(ordered)],
        )
