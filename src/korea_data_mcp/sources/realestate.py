"""Korean apartment sale prices and commercial-district data.

* 국토교통부 아파트 매매 실거래가 상세 자료 — ``RTMSDataSvcAptTradeDev``
  (dataset 15126468). Reported sale transactions per district and contract
  month; the feed's 만원 amount is converted to KRW.
* 소상공인시장진흥공단 상가(상권)정보 — ``storeListInDong`` (dataset 15012005).
  Registered shops per district with industry classification.

Both are floor-level public records: no owner, buyer or contact details are
published or emitted.
"""

from __future__ import annotations

import re
import statistics
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config
from ..cache import data_cache
from ..http import ApiError, UpstreamTimeout, get_json, get_text, time_left
from ..regions import SIGUNGU, sigungu_name

_AMOUNT_RE = re.compile(r"[^\d]")
_YYYYMM_RE = re.compile(r"^(\d{4})-?(\d{2})$")


def today_kst() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()


# --------------------------------------------------------------------------- #
# District lookup
# --------------------------------------------------------------------------- #
def resolve_district(region: str) -> tuple[str, str]:
    """Turn '강남구', '서울 강남구' or '11680' into ('11680', '서울특별시 강남구')."""
    text = str(region or "").strip()
    if not text:
        text = "11680"
    digits = re.sub(r"\D", "", text)
    if len(digits) == 5 and digits in SIGUNGU:
        return digits, SIGUNGU[digits]
    if len(digits) == 5:
        raise ValueError(
            f"Unknown district code '{digits}'. Use a 5-digit 법정동 code such as 11680 (강남구)."
        )

    query = text.replace("특별시", "").replace("광역시", "").replace("특별자치시", "").replace(" ", "")
    matches = [
        (code, name)
        for code, name in SIGUNGU.items()
        if query and query in name.replace(" ", "")
    ]
    if not matches:
        matches = [
            (code, name)
            for code, name in SIGUNGU.items()
            if query and query[-2:] and name.endswith(query[-2:])
        ]
    if not matches:
        raise ValueError(
            f"Could not find the district '{region}'. Try a name like '강남구' or a code like '11680'."
        )
    matches.sort(key=lambda pair: pair[1])
    return matches[0]


# --------------------------------------------------------------------------- #
# Apartment trades
# --------------------------------------------------------------------------- #
def _text(node: Any) -> str:
    return re.sub(r"\s+", " ", str(node.text or "")).strip() if node is not None else ""


def parse_apt_xml(xml_text: str) -> tuple[list[dict[str, Any]], int]:
    """Parse the RTMS XML response into records and the reported total count."""
    if not xml_text.strip():
        return [], 0
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ApiError(f"Apartment trade feed returned malformed XML: {exc}") from exc

    code = _text(root.find(".//resultCode"))
    if code and code not in {"000", "00"}:
        message = _text(root.find(".//resultMsg")) or "unknown error"
        raise ApiError(f"Apartment trade feed error: {message} (code {code})")

    total = 0
    total_text = _text(root.find(".//totalCount"))
    if total_text.isdigit():
        total = int(total_text)

    records: list[dict[str, Any]] = []
    for node in root.findall(".//item"):
        amount_text = _text(node.find("dealAmount"))
        amount_manwon = int(_AMOUNT_RE.sub("", amount_text) or 0) or None
        area_text = _text(node.find("excluUseAr"))
        try:
            area = float(area_text) if area_text else None
        except ValueError:
            area = None
        year = _text(node.find("dealYear"))
        month = _text(node.find("dealMonth")).zfill(2)
        day = _text(node.find("dealDay")).zfill(2)
        deal_date = f"{year}-{month}-{day}" if year and month.isdigit() and day.isdigit() else None
        records.append(
            {
                "complex": _text(node.find("aptNm")),
                "dong": _text(node.find("umdNm")),
                "areaM2": area,
                "priceManwon": amount_manwon,
                "priceKrw": amount_manwon * 10000 if amount_manwon else None,
                "floor": _text(node.find("floor")) or None,
                "buildYear": _text(node.find("buildYear")) or None,
                "dealDate": deal_date,
                "dealingType": _text(node.find("dealingGbn")) or None,
                "cancelled": _text(node.find("cdealType")) or None,
                "district": sigungu_name(_text(node.find("sggCd")) or None),
            }
        )
    return records, total


def normalize_month(month: str) -> str | None:
    text = str(month or "").strip()
    if not text:
        return None
    match = _YYYYMM_RE.match(text)
    if not match:
        raise ValueError("month must look like 202511 or 2025-11")
    return f"{match.group(1)}{match.group(2)}"


def _shift_month(months_back: int) -> str:
    today = today_kst()
    year, month = today.year, today.month
    month -= months_back
    while month <= 0:
        month += 12
        year -= 1
    return f"{year}{month:02d}"


async def latest_month(code: str) -> str:
    """Newest contract month with reported trades (data lags ~1-2 months)."""
    key = f"re:month:{code}"
    cached = data_cache.get(key)
    if cached:
        return cached

    async def find() -> str | None:
        for back in range(1, 9):
            left = time_left()
            if left is not None and left < 3.0:  # keep time for the real fetch
                return None
            candidate = _shift_month(back)
            try:
                text = await get_text(
                    config.APT_TRADE_ENDPOINT,
                    {
                        "serviceKey": config.data_api_key(),
                        "LAWD_CD": code,
                        "DEAL_YMD": candidate,
                        "pageNo": 1,
                        "numOfRows": 1,
                    },
                )
            except UpstreamTimeout:
                return None  # portal is not answering; do not guess or cache
            except ApiError:
                continue
            _, total = parse_apt_xml(text)
            if total:
                return candidate
        return None

    # Only a month confirmed by the feed is cached; a guess is not stored.
    found = await data_cache.get_or_set(key, config.CACHE_TTL["realestate"], find)
    return found or _shift_month(1)


async def trades(code: str, month: str | None = None, limit: int = 5) -> dict[str, Any]:
    """Apartment sale transactions for one district and contract month."""
    month = normalize_month(month) if month else await latest_month(code)
    month = month or await latest_month(code)

    async def load() -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        total: int | None = None
        for page in range(1, 4):
            text = await get_text(
                config.APT_TRADE_ENDPOINT,
                {
                    "serviceKey": config.data_api_key(),
                    "LAWD_CD": code,
                    "DEAL_YMD": month,
                    "pageNo": page,
                    "numOfRows": 1000,
                },
            )
            page_records, reported = parse_apt_xml(text)
            if total is None:
                total = reported
            records.extend(page_records)
            if not page_records:
                break
            if total is not None and len(records) >= total:
                break
        records.sort(key=lambda item: (item.get("priceManwon") or 0), reverse=True)
        return {"records": records, "total": total or len(records)}

    payload = await data_cache.get_or_set(
        f"re:trades:{code}:{month}", config.CACHE_TTL["realestate"], load
    )
    records = payload["records"]
    return {
        "districtCode": code,
        "district": SIGUNGU.get(code, code),
        "month": f"{month[:4]}-{month[4:]}",
        "items": records[: max(1, min(limit, 3000))],
        "total": payload["total"],
        "fetched": len(records),
    }


# --------------------------------------------------------------------------- #
# Commercial district
# --------------------------------------------------------------------------- #
async def commercial(code: str, pages: int = 2) -> dict[str, Any]:
    """Shop mix around a district from the SBDC store registry (sample-based)."""

    async def load() -> dict[str, Any]:
        industries: dict[str, int] = {}
        samples: list[dict[str, Any]] = []
        total = 0
        for page in range(1, pages + 1):
            payload = await get_json(
                config.STORE_ENDPOINT,
                {
                    "serviceKey": config.data_api_key(),
                    "pageNo": page,
                    "numOfRows": 100,
                    "divId": "signguCd",
                    "key": code,
                    "type": "json",
                },
            )
            body = (payload or {}).get("body") or {}
            try:
                total = int(body.get("totalCount") or total)
            except (TypeError, ValueError):
                pass
            items = body.get("items") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("indsMclsNm") or item.get("indsLclsNm") or "").strip()
                if name:
                    industries[name] = industries.get(name, 0) + 1
                if len(samples) < 5:
                    samples.append(
                        {
                            "name": str(item.get("bizesNm") or "").strip(),
                            "industry": name,
                            "dong": str(item.get("adongNm") or "").strip(),
                            "address": str(item.get("rdnm") or item.get("lnoAdr") or "").strip(),
                        }
                    )
        top = sorted(industries.items(), key=lambda pair: pair[1], reverse=True)[:8]
        return {
            "total": total,
            "sampled": sum(industries.values()),
            "topIndustries": [{"industry": name, "count": count} for name, count in top],
            "samples": samples,
        }

    return await data_cache.get_or_set(
        f"re:commercial:{code}", config.CACHE_TTL["realestate"], load
    )


# --------------------------------------------------------------------------- #
# District comparison
# --------------------------------------------------------------------------- #
def _summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    prices = [item["priceManwon"] for item in records if item.get("priceManwon")]
    per_m2 = [
        item["priceManwon"] / item["areaM2"]
        for item in records
        if item.get("priceManwon") and item.get("areaM2")
    ]
    complexes: dict[str, int] = {}
    for item in records:
        name = item.get("complex") or "unknown"
        complexes[name] = complexes.get(name, 0) + 1
    top = sorted(complexes.items(), key=lambda pair: pair[1], reverse=True)[:3]
    return {
        "count": len(records),
        "medianPriceManwon": statistics.median(prices) if prices else None,
        "averagePriceManwon": statistics.mean(prices) if prices else None,
        "minPriceManwon": min(prices) if prices else None,
        "maxPriceManwon": max(prices) if prices else None,
        "averagePerM2Manwon": statistics.mean(per_m2) if per_m2 else None,
        "topComplexes": [{"complex": name, "trades": count} for name, count in top],
    }


def _recent_months(count: int) -> list[str]:
    return [_shift_month(back) for back in range(1, count + 1)]


async def compare(districts: list[str], months: int = 3) -> dict[str, Any]:
    """Side-by-side sale-price summary for several districts."""
    months = max(1, min(int(months), 6))
    targets = [resolve_district(name) for name in (districts or [])][:6] or [resolve_district("강남구")]

    async def load_district(code: str, name: str) -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        monthly: list[dict[str, Any]] = []
        for month in _recent_months(months):
            result = await trades(code, month, limit=3000)
            records.extend(result["items"])
            monthly.append(
                {
                    "month": result["month"],
                    "reportedTrades": result["total"],
                    **_summary(result["items"]),
                }
            )
        latest = monthly[0]["medianPriceManwon"] if monthly else None
        oldest = monthly[-1]["medianPriceManwon"] if monthly else None
        change = None
        if latest and oldest:
            change = (latest - oldest) / oldest * 100
        return {
            "districtCode": code,
            "district": name,
            "months": months,
            "monthly": monthly,
            "summary": _summary(records),
            "medianChangePct": change,
        }

    results = []
    for code, name in targets:
        results.append(await load_district(code, name))
    return {"districts": results, "months": months}
