"""下载限速时段：解析、校验与按当前时间计算生效限速。

时段格式：{"start": "HH:MM", "end": "HH:MM", "limit_kb": int}。
- 开始 < 结束：当日区间 [start, end)
- 开始 > 结束：跨午夜区间 [start, 24:00) ∪ [00:00, end)
- limit_kb = 0 表示该时段不限速
- 未命中任何时段时回退到基础全局限速 download_speed_limit_kb
"""

from __future__ import annotations

import json
import re
from datetime import datetime, time as dt_time
from typing import Any, Optional

MAX_WINDOWS = 12
MAX_LIMIT_KB = 10_000_000
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def normalize_clock(value: Any) -> Optional[str]:
    """把 "8:05" / "08:05" 规范为 "08:05"；非法值返回 None。"""
    match = _TIME_RE.match(str(value or "").strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_schedule(raw: Any) -> list[dict[str, Any]]:
    """从 JSON 字符串或列表解析限速时段，忽略非法项（用于加载配置）。"""
    data = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return []
    if not isinstance(data, list):
        return []
    windows: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        start = normalize_clock(item.get("start"))
        end = normalize_clock(item.get("end"))
        try:
            limit = int(item.get("limit_kb", 0))
        except (TypeError, ValueError):
            continue
        if not start or not end or start == end or limit < 0 or limit > MAX_LIMIT_KB:
            continue
        windows.append({"start": start, "end": end, "limit_kb": limit})
        if len(windows) >= MAX_WINDOWS:
            break
    return windows


def _minutes(clock: str) -> int:
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)


def window_contains(window: dict[str, Any], current: dt_time) -> bool:
    now = current.hour * 60 + current.minute
    start = _minutes(window["start"])
    end = _minutes(window["end"])
    if start < end:
        return start <= now < end
    # 跨午夜：例如 22:00 - 08:00
    return now >= start or now < end


def windows_overlap(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """判断两个时段是否重叠（把跨午夜时段拆成两段比较）。"""

    def spans(window: dict[str, Any]) -> list[tuple[int, int]]:
        start, end = _minutes(window["start"]), _minutes(window["end"])
        return [(start, end)] if start < end else [(start, 1440), (0, end)]

    return any(
        a_start < b_end and b_start < a_end
        for a_start, a_end in spans(first)
        for b_start, b_end in spans(second)
    )


def resolve_speed_limit_kb(
    base_kb: int,
    windows: list[dict[str, Any]],
    enabled: bool,
    now: Optional[datetime] = None,
) -> tuple[int, Optional[dict[str, Any]]]:
    """返回 (当前生效限速 KB/s, 命中的时段或 None)。"""
    base = max(0, int(base_kb or 0))
    if not enabled or not windows:
        return base, None
    current = (now or datetime.now()).time()
    for window in windows:
        if window_contains(window, current):
            return max(0, int(window.get("limit_kb", 0))), window
    return base, None


def schedule_status(
    base_kb: int,
    windows: list[dict[str, Any]],
    enabled: bool,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    current = now or datetime.now()
    effective, window = resolve_speed_limit_kb(base_kb, windows, enabled, current)
    return {
        "base_kb": max(0, int(base_kb or 0)),
        "effective_kb": effective,
        "schedule_enabled": bool(enabled),
        "active_window": window,
        "server_time": current.strftime("%H:%M"),
    }
