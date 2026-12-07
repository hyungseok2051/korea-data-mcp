"""Apple Music Korea — official Marketing Tools RSS charts.

Apple publishes these feeds for programmatic use (no key, no scraping):
``https://rss.marketingtools.apple.com/api/v2/{country}/music/most-played/{limit}/{kind}.json``

The chart reflects what Korea is listening to right now; the genre list on each
entry lets a caller filter to K-Pop only.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from .. import config
from ..cache import data_cache
from ..http import ApiError, get_json

_ART_SIZE_RE = re.compile(r"/\d+x\d+bb\.(jpg|png)$")
_KPOP_GENRE = "k-pop"


def _upscale(url: Any, size: int = 1000) -> str | None:
    if not url or not isinstance(url, str):
        return None
    return _ART_SIZE_RE.sub(f"/{size}x{size}bb.jpg", url.strip())


def _iso_feed_time(value: Any) -> str | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    kst = parsed.astimezone(timezone(timedelta(hours=9)))
    return kst.strftime("%Y-%m-%d %H:%M KST")


def _feed_limit(limit: int) -> int:
    for allowed in config.APPLE_ALLOWED_LIMITS:
        if limit <= allowed:
            return allowed
    return config.APPLE_ALLOWED_LIMITS[-1]


def normalize_item(record: dict[str, Any], rank: int) -> dict[str, Any]:
    genres = [
        str(genre.get("name"))
        for genre in (record.get("genres") or [])
        if isinstance(genre, dict) and genre.get("name")
    ]
    return {
        "rank": rank,
        "title": str(record.get("name") or "").strip(),
        "artist": str(record.get("artistName") or "").strip(),
        "releaseDate": record.get("releaseDate"),
        "genres": genres,
        "isKpop": any(genre.lower() == _KPOP_GENRE for genre in genres),
        "url": record.get("url"),
        "artworkUrl": _upscale(record.get("artworkUrl100")),
    }


async def fetch_chart(kind: str = "songs", limit: int = 10, kpop_only: bool = False) -> dict[str, Any]:
    kind = "albums" if str(kind).lower().startswith("album") else "songs"
    limit = max(1, min(int(limit), 25))
    fetch_limit = _feed_limit(limit)

    async def load() -> dict[str, Any]:
        url = f"{config.APPLE_RSS_BASE}/{config.APPLE_COUNTRY}/music/most-played/{fetch_limit}/{kind}.json"
        payload = await get_json(url)
        feed = (payload or {}).get("feed") or {}
        results = feed.get("results") or []
        if not results:
            raise ApiError("Apple Music returned an empty chart for Korea")
        items = [normalize_item(record, index + 1) for index, record in enumerate(results)]
        return {
            "chart": "Apple Music Korea — most-played " + kind,
            "country": config.APPLE_COUNTRY,
            "updated": _iso_feed_time(feed.get("updated")),
            "fetched": fetch_limit,
            "items": items,
        }

    cache_key = f"charts:{kind}:{fetch_limit}"
    data: dict[str, Any] = await data_cache.get_or_set(
        cache_key, config.CACHE_TTL["charts"], load
    )
    items = data["items"]
    if kpop_only:
        items = [item for item in items if item["isKpop"]]
    return {
        **data,
        "items": items[:limit],
        "totalInChart": len(data["items"]),
        "kpopOnly": kpop_only,
    }
