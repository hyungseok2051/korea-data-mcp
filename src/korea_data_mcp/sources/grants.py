"""Startup and SME grant announcements — K-Startup + 기업마당 (bizinfo).

Both feeds are official data.go.kr datasets, refreshed daily:

* 창업진흥원 K-Startup 지원사업 공고 — ``kisedKstartupService02``
* 중소벤처기업부 기업마당 지원사업 공고 — ``1421000/bizinfo/pblancBsnsService``

Only public announcement facts are mapped. Contact names, e-mail addresses,
phone numbers and application-method fields are dropped, and every free-text
field passes through :func:`http.strip_contacts`.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config
from ..cache import data_cache
from ..http import ApiError, get_json, strip_contacts

PROVINCES = (
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
)
PROVINCE_ALIASES = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북",
    "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주",
    "전남광주통합특별시": "광주",
}

_DATE_TRIPLE = re.compile(r"(\d{4})\s*[.\-/년]?\s*(\d{1,2})\s*[.\-/월]?\s*(\d{1,2})")
_BRACKET_REGION = re.compile(r"^\s*\[([^\]]{2,10})\]")


def today_kst() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()


def _iso(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    match = _DATE_TRIPLE.search(text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _date_range(value: Any) -> tuple[str | None, str | None]:
    text = str(value or "")
    dates: list[str] = []
    for year, month, day in _DATE_TRIPLE.findall(text):
        try:
            dates.append(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    if not dates:
        return None, None
    return dates[0], (dates[1] if len(dates) > 1 else None)


def normalize_region(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if "전국" in text:
        return "전국"
    for alias, short in PROVINCE_ALIASES.items():
        if alias in text:
            return short
    for province in PROVINCES:
        if province in text:
            return province
    return None


def _region_from_title(title: str) -> str | None:
    match = _BRACKET_REGION.match(title)
    return normalize_region(match.group(1)) if match else None


def _region_from_hashtags(value: Any) -> str | None:
    text = str(value or "")
    if not text:
        return None
    found: list[str] = []
    for token in re.split(r"[,/|#]", text):
        region = normalize_region(token)
        if region and region not in found:
            found.append(region)
    if len(found) >= 5:  # a hashtag list covering most provinces means nationwide
        return "전국"
    return ", ".join(found) if found else None


def status_of(
    start: str | None, end: str | None, flag: Any = None, today: date | None = None
) -> str:
    today = today or today_kst()
    marker = str(flag or "").strip().upper()
    end_date = date.fromisoformat(end) if end else None
    start_date = date.fromisoformat(start) if start else None
    if marker == "N":
        return "closed"
    if end_date and end_date < today:
        return "closed"
    if start_date and start_date > today:
        return "upcoming"
    if marker == "Y" or start_date or end_date:
        return "open"
    return "unknown"


def days_left(end: str | None, today: date | None = None) -> int | None:
    if not end:
        return None
    today = today or today_kst()
    return (date.fromisoformat(end) - today).days


def _url(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("http://"):
        return "https://" + text[len("http://") :]
    if text.startswith("https://"):
        return text
    if re.match(r"^[\w.\-]+\.[a-z]{2,}(/|$)", text):
        return "https://" + text
    return None


def normalize_kstartup(record: dict[str, Any], today: date | None = None) -> dict[str, Any] | None:
    title = strip_contacts(record.get("biz_pbanc_nm") or record.get("pbanc_nm") or "")
    grant_id = str(record.get("pbanc_sn") or "").strip()
    if not title or not grant_id:
        return None
    start = _iso(record.get("pbanc_rcpt_bgng_dt"))
    end = _iso(record.get("pbanc_rcpt_end_dt"))
    return {
        "id": f"kstartup:{grant_id}",
        "source": "K-Startup",
        "title": title,
        "organization": strip_contacts(record.get("pbanc_ntrp_nm") or record.get("sprv_inst") or ""),
        "category": strip_contacts(record.get("supt_biz_clsfc") or ""),
        "target": strip_contacts(
            record.get("aply_trgt_ctnt") or record.get("aply_trgt") or record.get("biz_enyy") or ""
        ),
        "region": normalize_region(record.get("supt_regin")),
        "startDate": start,
        "endDate": end,
        "status": status_of(start, end, record.get("rcrt_prgs_yn"), today),
        "daysLeft": days_left(end, today),
        "url": _url(record.get("detl_pg_url") or record.get("biz_aply_url") or record.get("biz_gdnc_url")),
    }


def normalize_bizinfo(record: dict[str, Any], today: date | None = None) -> dict[str, Any] | None:
    title = strip_contacts(record.get("pblancNm") or "")
    grant_id = str(record.get("pblancId") or "").strip()
    if not title or not grant_id:
        return None
    start, end = _date_range(record.get("reqstBeginEndDe"))
    region = _region_from_hashtags(record.get("hashtags")) or _region_from_title(title)
    return {
        "id": f"bizinfo:{grant_id}",
        "source": "bizinfo",
        "title": title,
        "organization": strip_contacts(record.get("jrsdInsttNm") or record.get("excInsttNm") or ""),
        "category": strip_contacts(record.get("pldirSportRealmLclasCodeNm") or ""),
        "target": strip_contacts(record.get("trgetNm") or ""),
        "region": region,
        "startDate": start,
        "endDate": end,
        "status": status_of(start, end, None, today),
        "daysLeft": days_left(end, today),
        "url": _url(record.get("pblancUrl")),
    }


def _records(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    response = payload.get("response")
    body = response.get("body") if isinstance(response, dict) else payload.get("body")
    if isinstance(body, dict):
        items = body.get("items")
        if isinstance(items, list):
            return [row for row in items if isinstance(row, dict)]
        if isinstance(items, dict):
            item = items.get("item")
            if isinstance(item, list):
                return [row for row in item if isinstance(row, dict)]
            if isinstance(item, dict):
                return [item]
    return []


async def _collect_kstartup(keyword: str, region: str, pages: int) -> list[dict[str, Any]]:
    key = config.data_api_key()
    extra: dict[str, Any] = {}
    if keyword:
        extra["cond[biz_pbanc_nm::LIKE]"] = keyword
    if region and region != "전국":
        extra["cond[supt_regin::LIKE]"] = region

    last_error: ApiError | None = None
    for url in config.KSTARTUP_ENDPOINTS:
        rows: list[dict[str, Any]] = []
        try:
            for page in range(1, pages + 1):
                payload = await get_json(
                    url,
                    {
                        "serviceKey": key,
                        "page": page,
                        "perPage": 100,
                        "returnType": "json",
                        **extra,
                    },
                )
                page_rows = _records(payload, ("data",))
                rows.extend(page_rows)
                total = payload.get("totalCount") if isinstance(payload, dict) else None
                if not page_rows:
                    break
                try:  # the feed may return more rows per page than requested
                    if total is not None and len(rows) >= int(total):
                        break
                except (TypeError, ValueError):
                    pass
            return rows
        except ApiError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    return []


async def _collect_bizinfo(region: str, pages: int) -> list[dict[str, Any]]:
    key = config.data_api_key()
    base: dict[str, Any] = {"serviceKey": key, "dataType": "json"}
    if region and region != "전국":
        base["hashtags"] = region
    rows: list[dict[str, Any]] = []
    for page in range(1, pages + 1):
        payload = await get_json(
            config.BIZINFO_ENDPOINT,
            {**base, "pageNo": page, "pageUnit": 100},
        )
        page_rows = _records(payload, ("jsonArray", "items", "list"))
        rows.extend(page_rows)
        if not page_rows:
            break
    return rows


def _matches_keyword(item: dict[str, Any], keyword: str) -> bool:
    if not keyword:
        return True
    haystack = " ".join(
        str(item.get(field) or "")
        for field in ("title", "organization", "category", "target", "region")
    ).casefold()
    return keyword.casefold() in haystack


def _matches_region(item: dict[str, Any], region: str | None) -> bool:
    if not region:
        return True
    wanted = normalize_region(region) or region
    actual = item.get("region")
    if wanted == "전국":
        return True
    if not actual:
        return False
    return "전국" in actual or wanted in actual


async def all_items(pages: int = 2) -> list[dict[str, Any]]:
    """Every normalized announcement, merged and cached."""

    async def load() -> list[dict[str, Any]]:
        today = today_kst()
        rows: list[dict[str, Any]] = []
        errors: list[str] = []
        for loader, normalizer in (
            (lambda: _collect_kstartup("", "", pages), normalize_kstartup),
            (lambda: _collect_bizinfo("", 1), normalize_bizinfo),
        ):
            try:
                for raw in await loader():
                    item = normalizer(raw, today)
                    if item:
                        rows.append(item)
            except ApiError as exc:
                errors.append(str(exc))
        if not rows and errors:
            raise ApiError("; ".join(errors))
        rows.sort(
            key=lambda item: (item.get("startDate") or "", item.get("endDate") or ""),
            reverse=True,
        )
        return rows

    return await data_cache.get_or_set(f"grants:all:{pages}", config.CACHE_TTL["grants"], load)


async def search(
    keyword: str = "",
    region: str = "",
    limit: int = 5,
    include_closed: bool = False,
    pages: int = 2,
) -> dict[str, Any]:
    """Newest announcements first, merged from both feeds."""
    items = await all_items(pages)
    filtered = [
        item
        for item in items
        if _matches_keyword(item, keyword)
        and _matches_region(item, region)
        and (include_closed or item["status"] != "closed")
    ]
    return {"items": filtered[: max(1, min(limit, 50))], "scanned": len(items), "matched": len(filtered)}


async def match(
    target: str = "",
    region: str = "",
    keywords: list[str] | None = None,
    only_open: bool = True,
    limit: int = 20,
) -> dict[str, Any]:
    """Filter by eligibility and sort by deadline (closest first)."""
    keywords = [str(word).strip() for word in (keywords or []) if str(word).strip()]
    items = await all_items(3)

    matched: list[dict[str, Any]] = []
    target_lower = target.casefold()
    for item in items:
        if only_open and item["status"] == "closed":
            continue
        if not _matches_region(item, region):
            continue
        haystack = f"{item.get('title','')} {item.get('target','')} {item.get('category','')}".casefold()
        if target_lower and target_lower not in haystack:
            continue
        if keywords and not all(word.casefold() in haystack for word in keywords):
            continue
        matched.append(item)

    matched.sort(
        key=lambda item: (
            item["daysLeft"] is None,
            item["daysLeft"] if item["daysLeft"] is not None else 10**6,
        )
    )
    return {"items": matched[: max(1, min(limit, 100))], "scanned": len(items)}
