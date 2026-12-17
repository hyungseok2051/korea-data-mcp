"""korea-data-mcp — MCP server exposing Korean public data to AI agents.

Transports: ``stdio`` (default) and ``streamable-http`` (set ``MCP_TRANSPORT=http``).

Free tools answer straight from official feeds with no key:
``korea_kpop_top_charts``, ``korea_startup_grants_search``,
``korea_realestate_trades``, ``korea_tourism_search``.

Pro tools require a Polar.sh license key (``POLAR_LICENSE_KEY`` or the
``license_key`` argument) or an MCPize subscription (the gateway's
``X-MCPize-Subscription-ID`` header), and answer with an upgrade message when
unlicensed instead of raising.
"""

from __future__ import annotations

import os
from typing import Any

try:  # mcp < 2
    from mcp.server.fastmcp import Context  # type: ignore[no-redef]
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]
except Exception:  # mcp >= 2 renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as FastMCP  # type: ignore[no-redef]
    from mcp.server.mcpserver.context import Context  # type: ignore[no-redef]

from . import __version__, config, licensing
from .formatting import bullets, eok, header, krw, one_line, table, timestamp
from .http import ApiError, aclose, time_budget
from .sources import apple_music, grants, realestate, tourism

INSTRUCTIONS = """\
Korean public data for AI agents. Four free tools need no key: real-time K-Pop
charts from Apple Music Korea, the newest K-Startup / 기업마당 grant
announcements, apartment sale prices with the local commercial mix, and the
Korea Tourism Organization's official English attraction and festival data.

Three Pro tools (Polar.sh license key or an MCPize subscription, $15/month) add
bulk export of up to 100 rows per domain, eligibility-filtered grant matching
sorted by deadline, and district-by-district price comparison.

All data comes from official sources: Apple Music Marketing Tools RSS and the
data.go.kr OpenAPI portal (K-Startup 15125364, bizinfo 15157820, MOLIT
15126468, SBDC 15012005, KTO English 15101753). Responses are Markdown and cite
their source and fetch time. Amounts are KRW (억 = 100 million KRW).
"""


def _request_headers(ctx: Any) -> dict[str, str]:
    """HTTP headers of the current MCP request, lowercased; empty over stdio.

    The MCPize gateway identifies the caller with ``X-MCPize-*`` headers, so the
    Pro tools read them from the request the transport attached. mcp 2.x exposes
    ``Context.headers``; mcp 1.x keeps the raw request on ``request_context``.
    """
    headers: Any = None
    if ctx is not None:
        try:
            headers = getattr(ctx, "headers", None)
        except Exception:  # noqa: BLE001 - a context without headers is normal
            headers = None
        if not headers:
            try:
                request = ctx.request_context.request  # type: ignore[attr-defined]
                headers = getattr(request, "headers", None)
            except Exception:  # noqa: BLE001
                headers = None
    if not headers:
        return {}
    try:
        return {str(key).lower(): str(value) for key, value in dict(headers).items()}
    except Exception:  # noqa: BLE001
        return {}


def _missing_key_message() -> str:
    return (
        "### data.go.kr API key not configured\n\n"
        "This server needs a free data.go.kr OpenAPI key to read Korean public "
        "data. The operator sets it once:\n\n"
        "```\nDATA_GO_KR_API_KEY=<your 64-character service key>\n```\n\n"
        "Get one at https://www.data.go.kr (회원가입 → Open API → 활용신청), then "
        "restart the server. `korea_kpop_top_charts` works without a key."
    )


def _cap_limit(limit: int, cap: int) -> tuple[int, bool]:
    """Free tools are capped; Pro tools raise the cap. Returns (value, was_capped)."""
    try:
        wanted = int(limit)
    except (TypeError, ValueError):
        wanted = cap
    return max(1, min(wanted, cap)), wanted > cap


FREE_TIER_NOTE = "_Free tier returns up to {cap}; Pro returns up to 100 rows. {url}_"


def _error(tool: str, exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    if isinstance(exc, ValueError):
        return f"### {tool}: check the arguments\n\n{text}"
    return (
        f"### {tool} could not complete\n\n"
        f"{text}\n\n"
        "_Upstream public-data services occasionally time out; retrying in a minute usually works._"
    )


# --------------------------------------------------------------------------- #
# Free tool renderers
# --------------------------------------------------------------------------- #
def render_charts(result: dict[str, Any], tool: str) -> str:
    items = result["items"]
    lines = [
        header(
            f"Apple Music Korea — most-played {result['chart'].split()[-1]}",
            f"Chart updated {result.get('updated') or 'n/a'} · "
            f"{len(items)} of {result['totalInChart']} shown"
            + (" · K-Pop only" if result["kpopOnly"] else ""),
        ),
        "",
    ]
    if not items:
        lines.append("No entries matched the K-Pop filter for this chart.")
        return "\n".join(lines)
    rows = [
        [
            item["rank"],
            f"[{one_line(item['title'], 40)}]({item['url']})" if item.get("url") else one_line(item["title"], 40),
            one_line(item["artist"], 28),
            ", ".join(item["genres"][:2]),
            item.get("releaseDate") or "",
        ]
        for item in items
    ]
    lines.append(table(["#", "Title", "Artist", "Genre", "Released"], rows))
    lines.append("")
    lines.append(
        "_Source: Apple Music Marketing Tools RSS (kr storefront). "
        f"Fetched {timestamp()}._"
    )
    return "\n".join(lines)


def _grant_block(index: int, item: dict[str, Any]) -> str:
    deadline = item.get("endDate") or "no deadline listed"
    if item.get("daysLeft") is not None and item["status"] != "closed":
        deadline += f" (D-{item['daysLeft']})"
    lines = [f"{index}. **{item['title']}**"]
    meta = [item.get("organization") or "unknown organizer", item.get("source")]
    lines.append(f"   - {' · '.join(part for part in meta if part)}")
    detail = []
    if item.get("target"):
        detail.append(f"Target: {one_line(item['target'], 90)}")
    if item.get("category"):
        detail.append(f"Category: {item['category']}")
    if item.get("region"):
        detail.append(f"Region: {item['region']}")
    detail.append(f"Deadline: {deadline} ({item['status']})")
    lines.append("   - " + " · ".join(detail))
    if item.get("url"):
        lines.append(f"   - {item['url']}")
    return "\n".join(lines)


def render_grants(result: dict[str, Any], keyword: str, region: str) -> str:
    items = result["items"]
    subtitle_parts = [f"scanned {result['scanned']} announcements"]
    if keyword:
        subtitle_parts.append(f"keyword: {keyword}")
    if region:
        subtitle_parts.append(f"region: {region}")
    lines = [header("Startup & SME grant announcements", " · ".join(subtitle_parts)), ""]
    if not items:
        lines.append(
            "No open announcement matched. Try a broader keyword, another region, "
            "or include_closed=true."
        )
    else:
        lines.extend(_grant_block(i + 1, item) for i, item in enumerate(items))
    lines.append("")
    lines.append(
        "_Source: K-Startup (data.go.kr/15125364) + 기업마당 bizinfo (data.go.kr/15157820). "
        f"Fetched {timestamp()}._"
    )
    return "\n".join(lines)


def render_trades(result: dict[str, Any], commercial: dict[str, Any] | None) -> str:
    items = result["items"]
    lines = [
        header(
            f"Apartment sale prices — {result['district']}",
            f"Contract month {result['month']} · {result['total']} reported trades · "
            f"top {len(items)} by price"
            + (
                f" (from the {result['fetched']} highest-value records returned by the feed)"
                if result.get("fetched") and result["fetched"] < result["total"]
                else ""
            ),
        ),
        "",
    ]
    if items:
        rows = [
            [
                one_line(item["complex"], 24),
                item.get("dong") or "-",
                f"{item['areaM2']:.1f}" if item.get("areaM2") else "-",
                eok(item.get("priceManwon")),
                item.get("floor") or "-",
                item.get("dealDate") or "-",
                item.get("dealingType") or "-",
            ]
            for item in items
        ]
        lines.append(table(["Complex", "Dong", "m²", "Price", "Floor", "Deal date", "Type"], rows))
    else:
        lines.append(
            "No reported trades for this district and month. The feed lags about "
            "one month; try an earlier `month` (YYYYMM)."
        )

    if commercial:
        lines += ["", f"**Commercial mix — {result['district']}**"]
        lines.append(
            f"{commercial['total']:,} registered shops"
            + (
                f" (industry mix from a {commercial['sampled']}-shop sample)"
                if commercial.get("sampled")
                else ""
            )
        )
        if commercial["topIndustries"]:
            lines.append(
                "- Top industries: "
                + ", ".join(
                    f"{row['industry']} ({row['count']})" for row in commercial["topIndustries"]
                )
            )
        if commercial["samples"]:
            lines.append(
                "- Examples: "
                + "; ".join(
                    f"{one_line(sample['name'], 22)} ({sample['industry']})"
                    for sample in commercial["samples"][:3]
                )
            )

    lines.append("")
    lines.append(
        "_Source: MOLIT RTMS apartment trades (data.go.kr/15126468)"
        + (" + SBDC store registry (data.go.kr/15012005)" if commercial else "")
        + f". Fetched {timestamp()}._"
    )
    return "\n".join(lines)


def render_tourism(result: dict[str, Any], keyword: str, region: str) -> str:
    items = result["items"]
    subtitle = f"{result['type']} · region: {result['region']}"
    if keyword:
        subtitle += f" · keyword: {keyword}"
    lines = [header("Korea tourism & festivals (official English data)", subtitle), ""]
    if not items:
        lines.append("No place matched. Try a different keyword or region, or type 'attraction'.")
    for index, item in enumerate(items, start=1):
        lines.append(f"{index}. **{item['title']}** — {item['type']}")
        if item["address"]:
            lines.append(f"   - {item['address']}")
        coords = (
            f"{item['latitude']}, {item['longitude']}"
            if item.get("latitude") and item.get("longitude")
            else None
        )
        if coords:
            lines.append(f"   - Coordinates: {coords}")
        if item.get("image"):
            lines.append(f"   - Photo: {item['image']}")
        lines.append(f"   - TourAPI contentId: {item['contentId']}")
    lines.append("")
    lines.append(
        "_Source: Korea Tourism Organization English TourAPI (data.go.kr/15101753). "
        f"Fetched {timestamp()}._"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Pro renderers
# --------------------------------------------------------------------------- #
def render_bulk(report: dict[str, Any]) -> str:
    lines = [
        header(
            "Bulk export — Korean public data",
            f"{report['rowCount']} rows across {len(report['sections'])} domains · "
            f"max {report['limit']} rows per domain",
        ),
        "",
        table(
            ["Domain", "Rows", "Available"],
            [
                [section["title"], len(section["rows"]), section.get("available", "-")]
                for section in report["sections"]
            ],
        ),
        "",
    ]
    for section in report["sections"]:
        lines.append(f"### {section['title']}")
        if section.get("note"):
            lines.append(f"_{section['note']}_")
        if not section["rows"]:
            lines.append("No rows.")
            lines.append("")
            continue
        lines.append(table(section["columns"], section["rows"]))
        lines.append("")
    lines.append(
        f"_Generated {timestamp()} from Apple Music RSS + data.go.kr (K-Startup, bizinfo, "
        "MOLIT RTMS, SBDC, KTO English). Pro license verified._"
    )
    return "\n".join(lines)


def render_match(result: dict[str, Any], target: str, region: str) -> str:
    items = result["items"]
    subtitle = f"target: {target or 'any'} · region: {region or 'any'} · " \
               f"sorted by deadline · scanned {result['scanned']}"
    lines = [header("Grant matches", subtitle), ""]
    if not items:
        lines.append("No open announcement matched these filters.")
    else:
        rows = [
            [
                f"D-{item['daysLeft']}" if item["daysLeft"] is not None else "-",
                one_line(item["title"], 60),
                one_line(item.get("organization") or "-", 24),
                item.get("region") or "-",
                item.get("endDate") or "-",
            ]
            for item in items
        ]
        lines.append(table(["D-day", "Announcement", "Organizer", "Region", "Deadline"], rows))
        lines.append("")
        lines.append("**Links**")
        for item in items:
            if item.get("url"):
                lines.append(f"- {one_line(item['title'], 50)} — {item['url']}")
    lines.append("")
    lines.append(
        f"_Source: K-Startup + 기업마당 bizinfo. Fetched {timestamp()}. Pro license verified._"
    )
    return "\n".join(lines)


def render_compare(result: dict[str, Any]) -> str:
    districts = result["districts"]
    lines = [
        header(
            "Apartment price comparison",
            f"{len(districts)} districts · last {result['months']} contract months · "
            "prices are reported sale prices (억 = 100M KRW)",
        ),
        "",
    ]
    rows = []
    for entry in districts:
        summary = entry["summary"]
        change = entry.get("medianChangePct")
        rows.append(
            [
                entry["district"].split()[-1],
                summary["count"],
                eok(summary["medianPriceManwon"]),
                eok(summary["averagePriceManwon"]),
                eok(summary["averagePerM2Manwon"]),
                f"{change:+.1f}%" if change is not None else "-",
            ]
        )
    lines.append(
        table(
            ["District", "Trades", "Median price", "Average price", "Avg per m²", "3-mo change"],
            rows,
        )
    )
    for entry in districts:
        lines += ["", f"**{entry['district']} — top complexes**"]
        top = entry["summary"]["topComplexes"]
        if top:
            lines.append(
                ", ".join(f"{one_line(item['complex'], 24)} ({item['trades']})" for item in top)
            )
        lines.append("")
        lines.append(
            table(
                ["Month", "Trades", "Median price", "Avg per m²"],
                [
                    [
                        month["month"],
                        month["count"],
                        eok(month["medianPriceManwon"]),
                        eok(month["averagePerM2Manwon"]),
                    ]
                    for month in entry["monthly"]
                ],
            )
        )
    lines.append("")
    lines.append(
        f"_Source: MOLIT RTMS apartment trades (data.go.kr/15126468). Fetched {timestamp()}. "
        "Pro license verified._"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Server
# --------------------------------------------------------------------------- #
def build_server(host: str = "127.0.0.1", port: int = 8000) -> Any:
    kwargs: dict[str, Any] = {"name": config.SERVER_NAME, "instructions": INSTRUCTIONS}
    try:
        server = FastMCP(**kwargs, host=host, port=port, version=__version__)
    except TypeError:
        try:
            server = FastMCP(**kwargs, host=host, port=port)
        except TypeError:
            server = FastMCP(**kwargs)

    # ------------------------------------------------------------------ #
    # Free tier
    # ------------------------------------------------------------------ #
    @server.tool(
        name="korea_kpop_top_charts",
        description=(
            "Real-time Apple Music Korea chart (K-Pop and everything else Koreans are "
            "streaming now). Free, no key. Returns rank, title, artist, genre, release "
            "date and a link per entry. Use it for 'what's popular in Korea right now', "
            "music recommendations, or K-Pop trend checks. limit 1-25; chart='songs' or "
            "'albums'; kpop_only=true filters out non-K-Pop entries."
        ),
    )
    async def korea_kpop_top_charts(
        limit: int = 10, chart: str = "songs", kpop_only: bool = False
    ) -> str:
        try:
            async with time_budget():
                result = await apple_music.fetch_chart(chart, limit, kpop_only)
                return render_charts(result, "korea_kpop_top_charts")
        except Exception as exc:  # noqa: BLE001 - a tool must answer, not crash
            return _error("korea_kpop_top_charts", exc)

    @server.tool(
        name="korea_startup_grants_search",
        description=(
            "Latest Korean government startup and SME support announcements, merged from "
            "K-Startup (창업진흥원) and 기업마당 (bizinfo) and refreshed daily. Free, no key. "
            "Each result has title, organizer, eligibility target, region, deadline and the "
            "official application link. keyword matches title/organizer/target (Korean or "
            "English); region accepts '서울', '경기', '전국' and similar; include_closed=true "
            "also returns expired announcements. Returns at most 5 items."
        ),
    )
    async def korea_startup_grants_search(
        keyword: str = "", region: str = "", limit: int = 5, include_closed: bool = False
    ) -> str:
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget():
                limit, capped = _cap_limit(limit, 5)
                result = await grants.search(keyword, region, limit, include_closed)
                text = render_grants(result, keyword, region)
            if capped:
                text += "\n\n" + FREE_TIER_NOTE.format(cap=5, url=config.upgrade_url())
            return text
        except Exception as exc:  # noqa: BLE001
            return _error("korea_startup_grants_search", exc)

    @server.tool(
        name="korea_realestate_trades",
        description=(
            "Reported apartment sale prices (국토교통부 실거래가) for one Korean district and "
            "contract month, plus an optional commercial-district summary (shop count and "
            "industry mix) from the SBDC store registry. Free, no key. region accepts a "
            "district name like '강남구' or a 5-digit code like '11680'; month is YYYYMM and "
            "defaults to the newest month with data. Prices are given in 만원, 억 and KRW. "
            "Returns at most 5 trades sorted by price."
        ),
    )
    async def korea_realestate_trades(
        region: str = "11680",
        month: str = "",
        limit: int = 5,
        include_commercial: bool = False,
    ) -> str:
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget():
                limit, capped = _cap_limit(limit, 5)
                code, _ = realestate.resolve_district(region)
                result = await realestate.trades(code, month, limit)
                commercial = await realestate.commercial(code) if include_commercial else None
                text = render_trades(result, commercial)
            if capped:
                text += "\n\n" + FREE_TIER_NOTE.format(cap=5, url=config.upgrade_url())
            return text
        except Exception as exc:  # noqa: BLE001
            return _error("korea_realestate_trades", exc)

    @server.tool(
        name="korea_tourism_search",
        description=(
            "Korea Tourism Organization's official English data: attractions, festivals and "
            "events, cultural facilities, shopping, restaurants and lodging, with English "
            "addresses and coordinates. Free, no key. keyword is an English or Korean word "
            "('palace', 'festival', 'Busan'); region is a province/city name or a 2-digit "
            "area code; content_type is 'all', 'attraction', 'festival', 'culture', "
            "'shopping', 'restaurant', 'lodging' or 'leports'. Returns at most 5 places with "
            "a TourAPI contentId."
        ),
    )
    async def korea_tourism_search(
        keyword: str = "", region: str = "", content_type: str = "all", limit: int = 5
    ) -> str:
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget():
                limit, capped = _cap_limit(limit, 5)
                result = await tourism.search(keyword, region, content_type, limit)
                text = render_tourism(result, keyword, region)
            if capped:
                text += "\n\n" + FREE_TIER_NOTE.format(cap=5, url=config.upgrade_url())
            return text
        except Exception as exc:  # noqa: BLE001
            return _error("korea_tourism_search", exc)

    # ------------------------------------------------------------------ #
    # Pro tier
    # ------------------------------------------------------------------ #
    @server.tool(
        name="korea_data_bulk_export",
        description=(
            "Pro tool (Polar.sh license key or MCPize subscription, $15/month). Bulk export "
            "of up to 100 rows per "
            "domain across all four Korean data sets in one structured report: K-Pop chart, "
            "grant announcements, apartment trades (for `region`) and English tourism "
            "(matching `keyword`). domains defaults to all four; pass a subset such as "
            "['grants','realestate']. Without a valid license_key or MCPize subscription the "
            "tool answers with the "
            "free tools and the upgrade link instead of data."
        ),
    )
    async def korea_data_bulk_export(
        license_key: str = "",
        domains: list[str] | None = None,
        limit: int = 100,
        region: str = "11680",
        keyword: str = "",
        ctx: Context | None = None,
    ) -> str:
        headers = _request_headers(ctx)
        state = await licensing.verify(license_key, headers)
        if not state.licensed:
            return licensing.upgrade_message("korea_data_bulk_export", state, headers)
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget(config.BULK_UPSTREAM_BUDGET_SECONDS):
                limit = max(1, min(int(limit), 100))
            wanted = [str(d).strip().lower() for d in (domains or [])] or [
                "charts",
                "grants",
                "realestate",
                "tourism",
            ]
            sections: list[dict[str, Any]] = []
            row_count = 0

            if "charts" in wanted:
                chart = await apple_music.fetch_chart("songs", limit)
                rows = [
                    [item["rank"], one_line(item["title"], 40), one_line(item["artist"], 28),
                     ", ".join(item["genres"][:2]), item.get("releaseDate") or ""]
                    for item in chart["items"]
                ]
                sections.append(
                    {
                        "title": "Apple Music Korea — most-played songs",
                        "columns": ["#", "Title", "Artist", "Genre", "Released"],
                        "rows": rows,
                        "available": chart["totalInChart"],
                    }
                )
                row_count += len(rows)

            if "grants" in wanted:
                grants_result = await grants.search(keyword=keyword, limit=limit, include_closed=False, pages=2)
                rows = [
                    [
                        one_line(item["title"], 60),
                        one_line(item.get("organization") or "-", 24),
                        item.get("region") or "-",
                        item.get("endDate") or "-",
                        f"D-{item['daysLeft']}" if item.get("daysLeft") is not None else "-",
                    ]
                    for item in grants_result["items"]
                ]
                sections.append(
                    {
                        "title": "Startup & SME grants (open)",
                        "columns": ["Announcement", "Organizer", "Region", "Deadline", "D-day"],
                        "rows": rows,
                        "available": grants_result.get("matched", grants_result["scanned"]),
                        "note": "Newest first. Full eligibility text is on each announcement link in the free tool.",
                    }
                )
                row_count += len(rows)

            if "realestate" in wanted:
                code, district = realestate.resolve_district(region)
                trades = await realestate.trades(code, None, limit)
                rows = [
                    [
                        one_line(item["complex"], 24),
                        item.get("dong") or "-",
                        f"{item['areaM2']:.1f}" if item.get("areaM2") else "-",
                        eok(item.get("priceManwon")),
                        krw(item.get("priceKrw")),
                        item.get("dealDate") or "-",
                    ]
                    for item in trades["items"]
                ]
                sections.append(
                    {
                        "title": f"Apartment sale prices — {district} ({trades['month']})",
                        "columns": ["Complex", "Dong", "m²", "Price", "KRW", "Deal date"],
                        "rows": rows,
                        "available": trades["total"],
                    }
                )
                row_count += len(rows)

            if "tourism" in wanted:
                tour = await tourism.search(keyword, "", "all", limit)
                rows = [
                    [
                        one_line(item["title"], 50),
                        item["type"],
                        one_line(item["address"], 50),
                        item["contentId"],
                    ]
                    for item in tour["items"]
                ]
                sections.append(
                    {
                        "title": "Korea tourism (official English data)",
                        "columns": ["Place", "Type", "Address", "contentId"],
                        "rows": rows,
                        "available": tour["total"],
                    }
                )
                row_count += len(rows)

            return render_bulk(
                {"sections": sections, "rowCount": row_count, "limit": limit}
            )
        except Exception as exc:  # noqa: BLE001
            return _error("korea_data_bulk_export", exc)

    @server.tool(
        name="korea_startup_grants_match",
        description=(
            "Pro tool (Polar.sh license key or MCPize subscription, $15/month). "
            "Eligibility-aware grant matching: "
            "filters open Korean startup/SME announcements by target ('예비창업자', '중소기업', "
            "'청년'), region ('서울', '경기') and keywords, then sorts by closing date so the "
            "most urgent application is first. Returns D-day, deadline and the official link. "
            "Without a valid license_key or MCPize subscription it answers with the free tools "
            "and upgrade link."
        ),
    )
    async def korea_startup_grants_match(
        license_key: str = "",
        target: str = "",
        region: str = "",
        keywords: list[str] | None = None,
        limit: int = 20,
        only_open: bool = True,
        ctx: Context | None = None,
    ) -> str:
        headers = _request_headers(ctx)
        state = await licensing.verify(license_key, headers)
        if not state.licensed:
            return licensing.upgrade_message("korea_startup_grants_match", state, headers)
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget():
                result = await grants.match(target, region, keywords, only_open, limit)
                return render_match(result, target, region)
        except Exception as exc:  # noqa: BLE001
            return _error("korea_startup_grants_match", exc)

    @server.tool(
        name="korea_realestate_compare",
        description=(
            "Pro tool (Polar.sh license key or MCPize subscription, $15/month). Compares "
            "reported apartment sale "
            "prices across Korean districts — for example ['강남구','서초구','마포구'] — over "
            "the last 1-6 contract months: trade count, median and average price, average "
            "price per m², median change, top complexes and a monthly trend per district. "
            "Without a valid license_key or MCPize subscription it answers with the free tools "
            "and upgrade link."
        ),
    )
    async def korea_realestate_compare(
        license_key: str = "",
        districts: list[str] | None = None,
        months: int = 3,
        ctx: Context | None = None,
    ) -> str:
        headers = _request_headers(ctx)
        state = await licensing.verify(license_key, headers)
        if not state.licensed:
            return licensing.upgrade_message("korea_realestate_compare", state, headers)
        if not config.portal_available():
            return _missing_key_message()
        try:
            async with time_budget():
                result = await realestate.compare(districts or ["강남구"], months)
                return render_compare(result)
        except Exception as exc:  # noqa: BLE001
            return _error("korea_realestate_compare", exc)

    return server


def main() -> None:
    transport = os.environ.get("MCP_TRANSPORT", "").strip().lower()
    if not transport:
        # Cloud hosts (MCPize, Render, Railway, Fly) set PORT; desktop clients do not.
        transport = "http" if os.environ.get("PORT") else "stdio"
    host = os.environ.get("MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_PORT") or os.environ.get("PORT") or "8000")
    server = build_server(host=host, port=port)
    try:
        if transport in {"http", "streamable-http", "streamable_http"}:
            try:
                server.run(transport="streamable-http", host=host, port=port)
            except TypeError:
                server.run(transport="streamable-http")
        elif transport in {"sse"}:
            server.run(transport="sse")
        else:
            server.run(transport="stdio")
    finally:
        try:
            import anyio

            anyio.run(aclose)
        except Exception:  # noqa: BLE001 - shutdown best effort
            pass
