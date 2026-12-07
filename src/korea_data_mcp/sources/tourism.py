"""Korea Tourism Organization — official English tourism & festival data.

``B551011/EngService2`` on data.go.kr (dataset 15101753): attractions,
festivals, culture, shopping, restaurants and lodging with English titles,
addresses and coordinates. The feed's phone fields are never emitted.
"""

from __future__ import annotations

from typing import Any

from .. import config
from ..cache import data_cache
from ..http import ApiError, get_json

# TourAPI v4 English contentTypeId values.
CONTENT_TYPES: dict[str, str] = {
    "attraction": "76",
    "festival": "85",
    "culture": "78",
    "shopping": "79",
    "restaurant": "82",
    "lodging": "80",
    "leports": "75",
}
TYPE_LABELS: dict[str, str] = {
    "75": "leports",
    "76": "attraction",
    "78": "cultural facility",
    "79": "shopping",
    "80": "lodging",
    "82": "restaurant",
    "85": "festival / event",
}

# 법정동 시도코드 (lDongRegnCd)
REGION_CODES: dict[str, str] = {
    "서울": "11", "seoul": "11",
    "부산": "26", "busan": "26",
    "대구": "27", "daegu": "27",
    "인천": "28", "incheon": "28",
    "광주": "29", "gwangju": "29",
    "대전": "30", "daejeon": "30",
    "울산": "31", "ulsan": "31",
    "세종": "36", "sejong": "36",
    "경기": "41", "gyeonggi": "41",
    "강원": "51", "gangwon": "51",
    "충북": "43", "chungbuk": "43",
    "충남": "44", "chungnam": "44",
    "전북": "52", "jeonbuk": "52",
    "전남": "46", "jeonnam": "46",
    "경북": "47", "gyeongbuk": "47",
    "경남": "48", "gyeongnam": "48",
    "제주": "50", "jeju": "50",
}


def region_code(value: str) -> str | None:
    text = str(value or "").strip().lower()
    if not text:
        return None
    if text.isdigit():
        return text
    for key, code in REGION_CODES.items():
        if key in text:
            return code
    return None


def _items(payload: Any) -> list[dict[str, Any]]:
    body = ((payload or {}).get("response") or {}).get("body") or {}
    items = body.get("items")
    if isinstance(items, dict):
        item = items.get("item")
        if isinstance(item, list):
            return [row for row in item if isinstance(row, dict)]
        if isinstance(item, dict):
            return [item]
    if isinstance(items, list):
        return [row for row in items if isinstance(row, dict)]
    return []


def normalize(item: dict[str, Any]) -> dict[str, Any]:
    content_type = str(item.get("contenttypeid") or "")
    return {
        "contentId": str(item.get("contentid") or ""),
        "title": str(item.get("title") or "").strip(),
        "type": TYPE_LABELS.get(content_type, content_type or "unknown"),
        "address": " ".join(
            part for part in (str(item.get("addr1") or "").strip(), str(item.get("addr2") or "").strip()) if part
        ),
        "latitude": item.get("mapy"),
        "longitude": item.get("mapx"),
        "image": item.get("firstimage") or None,
        "regionCode": item.get("lDongRegnCd") or None,
        "modified": item.get("modifiedtime") or None,
    }


async def search(
    keyword: str = "",
    region: str = "",
    content_type: str = "all",
    limit: int = 5,
) -> dict[str, Any]:
    type_key = str(content_type or "all").strip().lower()
    if type_key not in {"all", *CONTENT_TYPES}:
        raise ValueError(
            f"content_type must be 'all' or one of: {', '.join(sorted(CONTENT_TYPES))}"
        )
    reg = region_code(region)
    limit = max(1, min(int(limit), 50))
    keyword = str(keyword or "").strip()

    async def load() -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "serviceKey": config.data_api_key(),
            "pageNo": 1,
            "numOfRows": min(100, max(limit * 4, 20)),
            "MobileOS": "ETC",
            "MobileApp": "korea-data-mcp",
            "_type": "json",
            "arrange": "C",
        }
        if type_key != "all":
            params["contentTypeId"] = CONTENT_TYPES[type_key]
        if reg:
            params["lDongRegnCd"] = reg

        endpoints = config.TOUR_SEARCH_ENDPOINTS if keyword else config.TOUR_ENDPOINTS
        last_error: ApiError | None = None
        for url in endpoints:
            request = dict(params)
            if keyword:
                request["keyword"] = keyword
            try:
                payload = await get_json(url, request)
                return [normalize(row) for row in _items(payload)]
            except ApiError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        return []

    cache_key = f"tour:{keyword}:{reg}:{type_key}:{limit}"
    items = await data_cache.get_or_set(cache_key, config.CACHE_TTL["tourism"], load)
    return {
        "items": items[:limit],
        "total": len(items),
        "region": region or "all",
        "type": type_key,
    }
