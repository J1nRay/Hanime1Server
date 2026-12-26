"""时间工具。统一使用带时区的 ISO 8601 字符串（UTC）。"""

from __future__ import annotations

from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
