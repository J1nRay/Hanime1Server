"""数据库层测试：旧库自动迁移与基础读写。"""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from app.db.database import Database

_LEGACY_DOWNLOADS_DDL = """
CREATE TABLE downloads (
    video_id     TEXT PRIMARY KEY,
    title        TEXT NOT NULL DEFAULT '',
    cover_url    TEXT NOT NULL DEFAULT '',
    series_title TEXT NOT NULL DEFAULT '',
    quality      TEXT NOT NULL DEFAULT '',
    filename     TEXT NOT NULL DEFAULT '',
    url          TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'queued',
    total_size   INTEGER NOT NULL DEFAULT 0,
    downloaded   INTEGER NOT NULL DEFAULT 0,
    error        TEXT NOT NULL DEFAULT '',
    retries      INTEGER NOT NULL DEFAULT 0,
    segments     TEXT NOT NULL DEFAULT '[]',
    created_at   TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL DEFAULT '',
    updated_at   TEXT NOT NULL DEFAULT ''
);
INSERT INTO downloads (video_id, title, status) VALUES ('legacy1', '旧版本任务', 'completed');
"""


async def test_legacy_database_gets_priority_column(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(_LEGACY_DOWNLOADS_DDL)
    conn.commit()
    conn.close()

    db = Database()
    await db.connect(path)
    try:
        columns = {row["name"] for row in await db.fetchall("PRAGMA table_info(downloads)")}
        assert {"priority", "queue_order"} <= columns

        row = await db.fetchone(
            "SELECT video_id, title, priority, queue_order FROM downloads WHERE video_id = 'legacy1'"
        )
        assert row["title"] == "旧版本任务"
        assert row["priority"] == 0
        assert row["queue_order"] == 0

        # 幂等：再次连接不报错、数据保留
        await db.close()
        await db.connect(path)
        row = await db.fetchone("SELECT priority, queue_order FROM downloads WHERE video_id = 'legacy1'")
        assert row["priority"] == 0 and row["queue_order"] == 0

        # 新表可用且 insert 返回自增主键
        pid = await db.insert("INSERT INTO playlists (name, created_at, updated_at) VALUES ('迁移后新建', '', '')")
        assert pid >= 1
        assert (await db.fetchone("SELECT name FROM playlists WHERE id = ?", (pid,)))["name"] == "迁移后新建"
    finally:
        await db.close()


async def test_transaction_commit_rollback_and_meta(tmp_path):
    db = Database()
    await db.connect(tmp_path / "tx.db")
    try:
        # 回滚：事务内写入在异常后不保留
        with pytest.raises(RuntimeError):
            async with db.transaction():
                await db.execute(
                    "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
                    ("tx1", "{}", "2026-01-01"),
                )
                assert await db.fetchone("SELECT 1 AS ok FROM favorites WHERE video_id = 'tx1'")
                raise RuntimeError("boom")
        assert await db.fetchone("SELECT 1 AS ok FROM favorites WHERE video_id = 'tx1'") is None

        # 提交：事务内多条写入在退出后可见、持久化
        async with db.transaction():
            await db.execute(
                "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
                ("tx2", "{}", "2026-01-01"),
            )
            await db.execute(
                "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
                ("tx3", "{}", "2026-01-01"),
            )
        assert await db.fetchone("SELECT 1 AS ok FROM favorites WHERE video_id = 'tx2'")

        # meta 读写与覆盖
        assert await db.get_meta("missing") == ""
        await db.set_meta("last_export", "2026-01-01T00:00:00")
        await db.set_meta("last_export", "2026-02-02T00:00:00")
        assert await db.get_meta("last_export") == "2026-02-02T00:00:00"
        await db.close()

        # 重新打开：提交的数据与 meta 仍在，回滚的数据仍不存在
        await db.connect(tmp_path / "tx.db")
        assert await db.fetchone("SELECT 1 AS ok FROM favorites WHERE video_id = 'tx2'")
        assert await db.fetchone("SELECT 1 AS ok FROM favorites WHERE video_id = 'tx1'") is None
        assert await db.get_meta("last_export") == "2026-02-02T00:00:00"
    finally:
        await db.close()


async def test_snapshot_to_file(tmp_path):
    db = Database()
    await db.connect(tmp_path / "source.db")
    try:
        await db.execute(
            "INSERT INTO favorites (video_id, snapshot, created_at) VALUES (?, ?, ?)",
            ("snap1", '{"video_id":"snap1","title":"快照"}', "2026-01-01"),
        )
        target = tmp_path / "out" / "snapshot.sqlite3"
        await db.snapshot_to(target)
        assert target.exists() and target.read_bytes().startswith(b"SQLite format 3\x00")

        conn = sqlite3.connect(target)
        try:
            assert conn.execute("SELECT video_id, snapshot FROM favorites").fetchall() == [
                ("snap1", '{"video_id":"snap1","title":"快照"}')
            ]
            assert {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} >= {
                "downloads",
                "favorites",
                "playlists",
                "meta",
            }
        finally:
            conn.close()

        # 目标已存在时可覆盖重新导出
        await db.snapshot_to(target)
        assert target.exists()
    finally:
        await db.close()


async def test_fresh_database_has_all_tables(tmp_path):
    db = Database()
    await db.connect(tmp_path / "fresh.db")
    try:
        tables = {row["name"] for row in await db.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {
            "downloads",
            "favorites",
            "watch_later",
            "watch_history",
            "playlists",
            "playlist_items",
            "meta",
        } <= tables
        conn = await db.fetchone("PRAGMA foreign_keys")
        assert list(conn.values())[0] == 1
    finally:
        await db.close()


async def test_other_tasks_cannot_join_or_read_a_rolled_back_transaction(tmp_path):
    db = Database()
    await db.connect(tmp_path / "tx.db")
    try:
        with pytest.raises(RuntimeError):
            async with db.transaction():
                await db.set_meta("import", "in progress")
                reader = asyncio.create_task(db.get_meta("import"))
                writer = asyncio.create_task(db.set_meta("progress", "42"))
                # 同一任务可嵌套，其他任务须等外层回滚。
                async with db.transaction():
                    assert await db.get_meta("import") == "in progress"
                raise RuntimeError("abort")
        await writer
        assert await reader == ""
        assert await db.get_meta("progress") == "42"
    finally:
        await db.close()


async def test_failed_batch_does_not_leak_into_next_commit(tmp_path):
    db = Database()
    await db.connect(tmp_path / "tx.db")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            await db.executemany("INSERT INTO meta VALUES (?, ?)", [("x", "1"), ("x", "2")])
        await db.set_meta("y", "3")
        assert await db.get_meta("x") == ""
    finally:
        await db.close()


async def test_snapshot_failure_keeps_last_good_copy(tmp_path):
    db = Database()
    await db.connect(tmp_path / "source.db")
    try:
        path = tmp_path / "saved.db"
        await db.snapshot_to(path)
        original = path.read_bytes()
        with pytest.raises(sqlite3.OperationalError):
            async with db.transaction():
                await db.set_meta("x", "uncommitted")
                await db.snapshot_to(path)
        assert path.read_bytes() == original
    finally:
        await db.close()
