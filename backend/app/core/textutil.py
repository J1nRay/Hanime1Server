"""文本处理工具：简繁转换、播放量解析、文件名清洗等。"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

_NUMBER_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(萬|万|千|k|m)?", re.IGNORECASE)
_SPACES_RE = re.compile(r"\s+")
_INVALID_FS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_TRAILING_COUNT_RE = re.compile(r"\s*[\(（]\s*\d+\s*[\)）]\s*$")


@lru_cache(maxsize=1)
def _converter():
    """懒加载 OpenCC 简繁转换器；未安装时返回 None（不转换，不影响运行）。"""
    try:
        from opencc import OpenCC
    except Exception:  # pragma: no cover - 取决于运行环境
        return None
    for name in ("t2s", "t2s.json"):
        try:
            return OpenCC(name)
        except Exception:
            continue
    return None


@lru_cache(maxsize=8192)
def to_simplified(text: str) -> str:
    """繁体转简体。转换器不可用时原样返回。"""
    if not text:
        return text
    cc = _converter()
    if cc is None:
        return text
    try:
        return cc.convert(text)
    except Exception:
        return text


def clean_text(text: str | None) -> str:
    """压缩空白字符、替换不间断空格并去掉首尾空白。"""
    if not text:
        return ""
    return _SPACES_RE.sub(" ", text.replace("\xa0", " ").replace("\u3000", " ")).strip()


def strip_trailing_count(name: str) -> str:
    """去掉标签末尾的计数，例如 "巨乳 (123)" -> "巨乳"。"""
    return _TRAILING_COUNT_RE.sub("", name or "").strip()


def parse_view_count(text: str | None) -> int:
    """解析中文/英文数量文本："1.2萬次" -> 12000，"3,456" -> 3456。"""
    if not text:
        return 0
    match = _NUMBER_RE.search(text)
    if not match:
        return 0
    try:
        number = float(match.group(1).replace(",", ""))
    except ValueError:
        return 0
    suffix = (match.group(2) or "").lower()
    multiplier = {"萬": 10000, "万": 10000, "千": 1000, "k": 1000, "m": 1000000}.get(suffix, 1)
    return int(number * multiplier)


def parse_date(text: str | None) -> str:
    """从 "2026-07-12" / "2026/7/2" 中提取标准 YYYY-MM-DD；失败返回空串。"""
    if not text:
        return ""
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return ""
    year, month, day = (int(part) for part in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


def sanitize_filename(name: str, *, max_length: int = 120, fallback: str = "video") -> str:
    """生成各平台都安全的文件名（不含扩展名）。"""
    cleaned = _INVALID_FS_RE.sub(" ", name or "")
    cleaned = _SPACES_RE.sub(" ", cleaned).strip(" .")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    return cleaned or fallback


def query_of(url: str | None) -> str:
    """取出 URL 中 ? 之后的原始查询串（不解码）。"""
    if not url or "?" not in url:
        return ""
    return url.split("?", 1)[1]


def safe_str(value: Any) -> str:
    return "" if value is None else str(value)
