import asyncio

from app.core.cache import AsyncTTLCache


async def test_cache_counts_once_and_releases_idle_locks():
    cache = AsyncTTLCache(maxsize=2)
    calls = 0

    async def build():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        return calls

    assert await asyncio.gather(*(cache.get_or_create("same", build) for _ in range(3))) == [1, 1, 1]
    for index in range(10):
        await cache.get_or_create(str(index), build)
    assert calls == 11
    assert cache.hits + cache.misses == 13
    assert not cache._locks


async def test_invalidation_during_fetch_prevents_stale_refill():
    cache = AsyncTTLCache()
    started = asyncio.Event()
    finish = asyncio.Event()

    async def slow():
        started.set()
        await finish.wait()
        return "old"

    pending = asyncio.create_task(cache.get_or_create("home", slow))
    await started.wait()
    cache.invalidate()
    finish.set()
    await pending
    assert cache.get("home") == (False, None)
