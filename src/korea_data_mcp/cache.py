"""Small TTL cache used for upstream data and license checks.

Data feeds are read-only and change slowly (charts every few minutes, public
announcements every few hours), so caching keeps the server responsive and the
data.go.kr daily quota low.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable


class TTLCache:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()
        self._key_locks: dict[str, asyncio.Lock] = {}

    def get(self, key: str) -> Any | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at < time.monotonic():
            self._entries.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        self._entries[key] = (time.monotonic() + max(0.0, ttl_seconds), value)

    def invalidate(self, prefix: str = "") -> None:
        for key in [k for k in self._entries if k.startswith(prefix)]:
            self._entries.pop(key, None)

    async def get_or_set(
        self,
        key: str,
        ttl_seconds: float,
        factory: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Return a cached value, or run ``factory`` once and cache its result.

        Errors are not cached here: callers that want a negative cache (license
        checks) set it explicitly.
        """
        cached = self.get(key)
        if cached is not None:
            return cached

        async with self._lock:
            key_lock = self._key_locks.setdefault(key, asyncio.Lock())
        async with key_lock:
            cached = self.get(key)
            if cached is not None:
                return cached
            value = await factory()
            self.set(key, value, ttl_seconds)
            return value


data_cache = TTLCache()
