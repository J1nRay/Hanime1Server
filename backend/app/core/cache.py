"""支持 TTL 与容量上限的异步 LRU 缓存，带单飞（single-flight）防击穿。"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any, Awaitable, Callable
from weakref import WeakValueDictionary


class AsyncTTLCache:
    def __init__(self, maxsize: int = 128, ttl: float = 600.0, name: str = "") -> None:
        self.maxsize = maxsize
        self.ttl = ttl
        self.name = name
        self._entries: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self.hits = 0
        self.misses = 0

    # ---- 基础读写 ----
    def get(self, key: str) -> tuple[bool, Any]:
        entry = self._entries.get(key)
        if entry is None:
            self.misses += 1
            return False, None
        expires_at, value = entry
        if expires_at < time.monotonic():
            self._entries.pop(key, None)
            self.misses += 1
            return False, None
        self._entries.move_to_end(key)
        self.hits += 1
        return True, value

    def set(self, key: str, value: Any) -> None:
        if key in self._entries:
            self._entries.pop(key)
        elif len(self._entries) >= self.maxsize:
            self._entries.popitem(last=False)
        self._entries[key] = (time.monotonic() + self.ttl, value)

    async def get_or_create(self, key: str, factory: Callable[[], Awaitable[Any]]) -> Any:
        """命中则返回缓存；未命中时同一 key 只执行一次 factory。异常不缓存。"""
        # 等待者持有强引用，最后一个请求退出后锁可自动回收。
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit, value = self.get(key)
            if hit:
                return value
            value = await factory()
            if value is not None and self._locks.get(key) is lock:
                self.set(key, value)
            return value

    # ---- 维护 ----
    def invalidate(self, prefix: str | None = None) -> int:
        if prefix is None:
            count = len(self._entries)
            self._entries.clear()
            self._locks.clear()
        else:
            keys = [k for k in self._entries if k.startswith(prefix)]
            for key in keys:
                self._entries.pop(key, None)
            count = len(keys)
            for key in list(self._locks):
                if key.startswith(prefix):
                    self._locks.pop(key, None)
        return count

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "name": self.name,
            "entries": len(self._entries),
            "maxsize": self.maxsize,
            "ttl": self.ttl,
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 3) if total else 0.0,
        }
