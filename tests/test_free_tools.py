"""Free-tier live tests: the four free tools must return real data with no key.

Every response is written to ``tests/outputs/`` so the evidence survives the run.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from conftest import REQUIRES_API_KEY, call_text, mcp_session, tool_names

OUT = Path(__file__).resolve().parent / "outputs"
OUT.mkdir(exist_ok=True)

pytestmark = pytest.mark.asyncio


def save(name: str, text: str) -> None:
    (OUT / f"{name}.md").write_text(text + "\n", encoding="utf-8")


async def test_all_seven_tools_are_registered():
    async with mcp_session() as session:
        names = sorted(await tool_names(session))
    assert names == sorted(
        [
            "korea_kpop_top_charts",
            "korea_startup_grants_search",
            "korea_realestate_trades",
            "korea_tourism_search",
            "korea_data_bulk_export",
            "korea_startup_grants_match",
            "korea_realestate_compare",
        ]
    )


async def test_kpop_charts_live():
    async with mcp_session() as session:
        text = await call_text(session, "korea_kpop_top_charts", {"limit": 10})
    save("free_kpop_charts", text)
    assert "Apple Music Korea" in text
    assert "| 1 " in text or "| 1 |" in text
    ranks = re.findall(r"^\|\s*(\d+)\s*\|", text, flags=re.M)
    assert len(ranks) == 10, text


@REQUIRES_API_KEY
async def test_startup_grants_search_live():
    async with mcp_session() as session:
        text = await call_text(
            session, "korea_startup_grants_search", {"keyword": "", "limit": 5}
        )
    save("free_startup_grants", text)
    assert "Startup & SME grant announcements" in text
    assert "scanned" in text
    assert "Deadline:" in text or "No open announcement" in text


@REQUIRES_API_KEY
async def test_realestate_trades_live():
    async with mcp_session() as session:
        text = await call_text(
            session,
            "korea_realestate_trades",
            {"region": "강남구", "limit": 5, "include_commercial": True},
        )
    save("free_realestate_trades", text)
    assert "Apartment sale prices — 서울특별시 강남구" in text
    assert "reported trades" in text
    assert "Commercial mix" in text
    assert "registered shops" in text


@REQUIRES_API_KEY
async def test_tourism_search_live():
    async with mcp_session() as session:
        text = await call_text(
            session,
            "korea_tourism_search",
            {"region": "서울", "content_type": "festival", "limit": 5},
        )
    save("free_tourism_search", text)
    assert "Korea tourism" in text
    assert "TourAPI contentId" in text


@REQUIRES_API_KEY
async def test_realestate_requires_known_district():
    async with mcp_session() as session:
        text = await call_text(
            session, "korea_realestate_trades", {"region": "Atlantis", "limit": 3}
        )
    save("free_realestate_bad_region", text)
    assert "Could not find the district" in text


async def test_chart_works_without_any_key_and_others_explain_setup():
    """The key-free path: charts answer, data.go.kr tools explain what is missing."""
    async with mcp_session(DATA_GO_KR_API_KEY="") as session:
        chart = await call_text(session, "korea_kpop_top_charts", {"limit": 3})
        grants_text = await call_text(session, "korea_startup_grants_search", {"limit": 3})
    assert "Apple Music Korea" in chart
    assert "data.go.kr API key not configured" in grants_text
    assert "Traceback" not in grants_text


@REQUIRES_API_KEY
async def test_free_tier_limit_is_capped_at_five():
    """A free caller cannot pull 50 grant rows by passing limit=50."""
    async with mcp_session() as session:
        text = await call_text(session, "korea_startup_grants_search", {"limit": 50})
    save("free_startup_grants_capped", text)
    assert "Free tier returns up to 5" in text
    open_items = re.findall(r"^\s*\d+\. \*\*", text, flags=re.M)
    assert len(open_items) <= 5, text
