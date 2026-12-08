"""Small TTL cache used for upstream data and license checks.

Data feeds are read-only and change slowly (charts every few minutes, public
announcements every few hours), so caching keeps the server responsive and the
data.go.kr daily quota low.

Refreshes are single-flight: when a key is already being fetched, other callers
share that one fetch. They wait for it only up to ``wait_timeout`` — a stalled
portal must never leave a later request parked behind it indefinitely, which is
what an unbounded per-key lock did before.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from . import config
from .http import ApiError


class TTLCache:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[float, Any]] = {}
        self._inflight: dict[str, asyncio.Future[Any]] = {}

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
        wait_timeout: float | None = None,
    ) -> Any:
        """Return a cached value, or run ``factory`` once and cache its result.

        Errors are not cached here: callers that want a negative cache (license
        checks) set it explicitly.
        """
        cached = self.get(key)
        if cached is not None:
            return cached

        shared = self._inflight.get(key)
        if shared is None:
            shared = asyncio.ensure_future(self._fill(key, ttl_seconds, factory))
            self._inflight[key] = shared
            shared.add_done_callback(lambda done, k=key: self._forget(k, done))
            return await shared

        # Another request is already refreshing this key: share it, but do not
        # hang on it for longer than the caller can afford to wait.
        budget = config.CACHE_WAIT_TIMEOUT_SECONDS if wait_timeout is None else wait_timeout
        try:
            return await asyncio.wait_for(asyncio.shield(shared), timeout=budget)
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ApiError(
                f"the {key.split(':')[0]} feed is still refreshing upstream; "
                "try again in a few seconds"
            ) from exc

    async def _fill(
        self, key: str, ttl_seconds: float, factory: Callable[[], Awaitable[Any]]
    ) -> Any:
        value = await factory()
        self.set(key, value, ttl_seconds)
        return value

    def _forget(self, key: str, done: "asyncio.Future[Any]") -> None:
        if self._inflight.get(key) is done:
            self._inflight.pop(key, None)
        if not done.cancelled():  # mark the outcome as retrieved; nobody may await it
            done.exception()


data_cache = TTLCache()
