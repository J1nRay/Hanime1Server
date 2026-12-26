"""基于 aiosqlite 的轻量数据访问层。"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Optional

import aiosqlite

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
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
    priority     INTEGER NOT NULL DEFAULT 0,
    queue_order  INTEGER NOT NULL DEFAULT 0,
    segments     TEXT NOT NULL DEFAULT '[]',
    created_at   TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL DEFAULT '',
    updated_at   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS favorites (
    video_id   TEXT PRIMARY KEY,
    snapshot   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_later (
    video_id   TEXT PRIMARY KEY,
    snapshot   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_history (
    video_id  TEXT PRIMARY KEY,
    snapshot  TEXT NOT NULL,
    position  REAL NOT NULL DEFAULT 0,
    duration  REAL NOT NULL DEFAULT 0,
    finished  INTEGER NOT NULL DEFAULT 0,
    watched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id INTEGER NOT NULL,
    video_id    TEXT NOT NULL,
    snapshot    TEXT NOT NULL,
    position    INTEGER NOT NULL DEFAULT 0,
    added_at    TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (playlist_id, video_id)
);

CREATE INDEX IF NOT EXISTS idx_watch_history_watched_at ON watch_history (watched_at DESC);
CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads (status);
CREATE INDEX IF NOT EXISTS idx_playlist_items_position ON playlist_items (playlist_id, position);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS scheduled_jobs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    name                    TEXT NOT NULL DEFAULT '',
    action                  TEXT NOT NULL DEFAULT 'backup',
    trigger                 TEXT NOT NULL DEFAULT 'daily',
    time                    TEXT NOT NULL DEFAULT '03:30',
    interval_minutes        INTEGER NOT NULL DEFAULT 360,
    enabled                 INTEGER NOT NULL DEFAULT 1,
    backup_keep             INTEGER NOT NULL DEFAULT 7,
    backup_include_settings INTEGER NOT NULL DEFAULT 1,
    next_run_at             TEXT NOT NULL DEFAULT '',
    last_run_at             TEXT NOT NULL DEFAULT '',
    last_status             TEXT NOT NULL DEFAULT '',
    last_message            TEXT NOT NULL DEFAULT '',
    created_at              TEXT NOT NULL DEFAULT '',
    updated_at              TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_due ON scheduled_jobs (enabled, next_run_at);

CREATE TABLE IF NOT EXISTS schedule_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id       INTEGER NOT NULL DEFAULT 0,
    job_name     TEXT NOT NULL DEFAULT '',
    action       TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL DEFAULT 'manual',
    status       TEXT NOT NULL DEFAULT 'success',
    message      TEXT NOT NULL DEFAULT '',
    started_at   TEXT NOT NULL DEFAULT '',
    finished_at  TEXT NOT NULL DEFAULT '',
    duration_ms  INTEGER NOT NULL DEFAULT 0,
    alert_sent   INTEGER NOT NULL DEFAULT 0,
    alert_detail TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_schedule_runs_started ON schedule_runs (id DESC);
CREATE INDEX IF NOT EXISTS idx_schedule_runs_job ON schedule_runs (job_id, id DESC);
"""

# 旧数据库的增量迁移：表名 → [(列名, 列定义)]
MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "downloads": [
        ("priority", "INTEGER NOT NULL DEFAULT 0"),
        ("queue_order", "INTEGER NOT NULL DEFAULT 0"),
        ("download_root", "TEXT NOT NULL DEFAULT ''"),
    ],
}


class Database:
    def __init__(self) -> None:
        self._conn: Optional[aiosqlite.Connection] = None
        self._path: Optional[Path] = None
        self._lock = asyncio.Lock()
        self._owner: asyncio.Task | None = None

    @property
    def connected(self) -> bool:
        return self._conn is not None

    async def connect(self, path: Path) -> None:
        if self._conn is not None:
            await self.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._lock = asyncio.Lock()
        self._conn = await aiosqlite.connect(str(path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA synchronous=NORMAL")
        await self._conn.executescript(SCHEMA)
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.commit()
        await self._migrate()
        logger.info("数据库已连接: %s", path)

    async def _migrate(self) -> None:
        """为旧版本数据库补齐新增列（幂等）。"""
        for table, columns in MIGRATIONS.items():
            rows = await self.fetchall(f"PRAGMA table_info({table})")
            existing = {row["name"] for row in rows}
            for column, ddl in columns:
                if column in existing:
                    continue
                await self.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                logger.info("数据库迁移：已为 %s 添加列 %s", table, column)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
            logger.info("数据库连接已关闭")

    def _require(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("数据库尚未初始化")
        return self._conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """共享连接只允许当前任务嵌套，其他读写须等最外层提交或回滚。"""
        task = asyncio.current_task()
        if self._owner is task:
            yield self._require()
            return
        async with self._lock:
            conn = self._require()
            self._owner = task
            try:
                yield conn
                if conn.in_transaction:
                    await conn.commit()
            except BaseException:
                await conn.rollback()
                raise
            finally:
                self._owner = None

    async def execute(self, sql: str, params: Iterable[Any] = ()) -> None:
        async with self.transaction() as conn:
            await conn.execute(sql, tuple(params))

    async def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        """执行 INSERT 并返回自增主键。"""
        async with self.transaction() as conn:
            cursor = await conn.execute(sql, tuple(params))
            return int(cursor.lastrowid or 0)

    async def executemany(self, sql: str, seq: Iterable[Iterable[Any]]) -> None:
        async with self.transaction() as conn:
            await conn.executemany(sql, [tuple(p) for p in seq])

    async def get_meta(self, key: str) -> str:
        row = await self.fetchone("SELECT value FROM meta WHERE key = ?", (key,))
        return str(row["value"]) if row is not None else ""

    async def set_meta(self, key: str, value: str) -> None:
        await self.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    async def snapshot_to(self, target: Path) -> None:
        """导出一致的 SQLite 数据库快照（VACUUM INTO，可在 WAL 模式下运行）。"""
        target.parent.mkdir(parents=True, exist_ok=True)
        if self._path is not None and target.resolve() == self._path.resolve():
            raise ValueError("快照不能覆盖正在使用的数据库")
        async with self.transaction() as conn:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                snapshot = Path(folder) / "snapshot.db"
                await conn.execute("VACUUM INTO ?", (str(snapshot),))
                snapshot.replace(target)

    async def fetchall(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        async with self.transaction() as conn:
            rows = await conn.execute_fetchall(sql, tuple(params))
        return [dict(row) for row in rows]

    async def fetchone(self, sql: str, params: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        async with self.transaction() as conn:
            async with conn.execute(sql, tuple(params)) as cursor:
                row = await cursor.fetchone()
        return dict(row) if row is not None else None
