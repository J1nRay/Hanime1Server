"""限速时段核心逻辑测试：时间规范化、JSON 解析、跨午夜匹配、重叠检测。"""

from __future__ import annotations

from datetime import datetime

from app.core.schedule import (
    normalize_clock,
    parse_schedule,
    resolve_speed_limit_kb,
    schedule_status,
    windows_overlap,
)


def at(hour: int, minute: int) -> datetime:
    return datetime(2026, 12, 26, hour, minute)


def test_normalize_and_parse_schedule():
    assert normalize_clock("8:05") == "08:05"
    assert normalize_clock("23:59") == "23:59"
    assert normalize_clock("24:00") is None
    assert normalize_clock("12:60") is None
    assert normalize_clock("abc") is None
    assert normalize_clock(None) is None

    parsed = parse_schedule(
        '[{"start":"22:00","end":"8:00","limit_kb":256},'
        '{"start":"bad","end":"01:00","limit_kb":1},'
        '{"start":"10:00","end":"10:00","limit_kb":10},'
        '{"start":"12:00","end":"13:00","limit_kb":-1}]'
    )
    assert parsed == [{"start": "22:00", "end": "08:00", "limit_kb": 256}]
    assert parse_schedule("") == []
    assert parse_schedule("not json") == []
    assert parse_schedule(None) == []
    assert parse_schedule({"start": "01:00"}) == []


def test_resolve_speed_limit_windows_and_fallback():
    windows = [
        {"start": "22:00", "end": "08:00", "limit_kb": 128},
        {"start": "12:00", "end": "14:00", "limit_kb": 0},
        {"start": "08:00", "end": "09:00", "limit_kb": 64},
    ]
    # 未启用：始终使用基础限速
    assert resolve_speed_limit_kb(512, windows, False, at(23, 0)) == (512, None)
    # 跨午夜时段：起点包含、终点不包含
    effective, window = resolve_speed_limit_kb(512, windows, True, at(22, 0))
    assert effective == 128 and window == windows[0]
    effective, window = resolve_speed_limit_kb(512, windows, True, at(3, 0))
    assert effective == 128 and window == windows[0]
    effective, window = resolve_speed_limit_kb(512, windows, True, at(8, 0))
    assert effective == 64 and window == windows[2]
    # 未命中任何时段：回退基础限速
    assert resolve_speed_limit_kb(512, windows, True, at(9, 0)) == (512, None)
    assert resolve_speed_limit_kb(512, windows, True, at(21, 59)) == (512, None)
    # 时段限速为 0 表示该时段不限速（即使基础限速非 0）
    effective, window = resolve_speed_limit_kb(512, windows, True, at(12, 30))
    assert effective == 0 and window == windows[1]
    assert resolve_speed_limit_kb(512, windows, True, at(14, 0)) == (512, None)
    # 无时段配置或基础值为负数
    assert resolve_speed_limit_kb(-5, [], True, at(12, 0)) == (0, None)


def test_windows_overlap_detection():
    overnight = {"start": "22:00", "end": "08:00", "limit_kb": 100}
    assert windows_overlap(overnight, {"start": "07:00", "end": "09:00", "limit_kb": 1})
    assert windows_overlap(overnight, {"start": "21:00", "end": "23:00", "limit_kb": 1})
    assert windows_overlap(overnight, {"start": "23:30", "end": "01:00", "limit_kb": 1})
    assert windows_overlap(overnight, {"start": "23:00", "end": "07:00", "limit_kb": 1})
    assert not windows_overlap(overnight, {"start": "08:00", "end": "21:00", "limit_kb": 1})
    assert not windows_overlap(
        {"start": "12:00", "end": "14:00", "limit_kb": 1},
        {"start": "14:00", "end": "15:00", "limit_kb": 1},
    )
    assert not windows_overlap(
        {"start": "08:00", "end": "09:00", "limit_kb": 1},
        {"start": "09:00", "end": "10:00", "limit_kb": 1},
    )


def test_schedule_status_shape():
    windows = [{"start": "00:00", "end": "23:59", "limit_kb": 99}]
    status = schedule_status(300, windows, True, at(10, 30))
    assert status["base_kb"] == 300
    assert status["effective_kb"] == 99
    assert status["schedule_enabled"] is True
    assert status["active_window"] == windows[0]
    assert status["server_time"] == "10:30"
    idle = schedule_status(300, windows, False, at(10, 30))
    assert idle["effective_kb"] == 300 and idle["active_window"] is None
