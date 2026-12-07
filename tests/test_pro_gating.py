"""Pro-tier gating: no key, invalid key, valid key, and license caching.

The Polar.sh API is replaced by ``tests/mock_polar.py``; the rest of the stack
(stdio transport, tool schema, data sources) is the real server.
"""

from __future__ import annotations

import pytest

from conftest import REQUIRES_API_KEY, call_text, mcp_session
from mock_polar import VALID_KEY, start_mock_polar

pytestmark = pytest.mark.asyncio

ORG_ID = "00000000-0000-4000-8000-000000000000"


@pytest.fixture(scope="module")
def polar():
    mock = start_mock_polar()
    yield mock
    mock.stop()


def env_for(polar) -> dict[str, str]:
    return {
        "POLAR_API_BASE": polar.base_url,
        "POLAR_ORGANIZATION_ID": ORG_ID,
        "POLAR_LICENSE_KEY": "",
    }


async def test_pro_tools_block_without_key(polar):
    async with mcp_session(**env_for(polar)) as session:
        bulk = await call_text(session, "korea_data_bulk_export", {"limit": 3})
        match = await call_text(session, "korea_startup_grants_match", {"target": "중소기업"})
        compare = await call_text(session, "korea_realestate_compare", {"months": 1})

    for text, tool in (
        (bulk, "korea_data_bulk_export"),
        (match, "korea_startup_grants_match"),
        (compare, "korea_realestate_compare"),
    ):
        assert f"{tool} is a Pro tool" in text
        assert "Upgrade: https://polar.sh/" in text
        assert "korea_kpop_top_charts" in text  # free alternatives are offered
        assert "Traceback" not in text
        assert "\"detail\"" not in text


async def test_invalid_key_is_rejected_cleanly(polar):
    async with mcp_session(**env_for(polar)) as session:
        text = await call_text(
            session,
            "korea_data_bulk_export",
            {"license_key": "TEST-WRONG-KEY", "domains": ["charts"], "limit": 3},
        )
    assert "is a Pro tool" in text
    assert "rejected by Polar.sh" in text
    assert "TEST-WRONG-KEY" not in text  # the key itself is never echoed


@REQUIRES_API_KEY
async def test_valid_key_unlocks_all_three_pro_tools_and_is_cached(polar):
    async with mcp_session(**env_for(polar)) as session:
        bulk = await call_text(
            session,
            "korea_data_bulk_export",
            {"license_key": VALID_KEY, "domains": ["charts", "grants"], "limit": 5},
        )
        first_calls = polar.count(VALID_KEY)
        bulk_again = await call_text(
            session,
            "korea_data_bulk_export",
            {"license_key": VALID_KEY, "domains": ["charts"], "limit": 3},
        )
        second_calls = polar.count(VALID_KEY)
        match = await call_text(
            session,
            "korea_startup_grants_match",
            {"license_key": VALID_KEY, "limit": 5},
        )
        compare = await call_text(
            session,
            "korea_realestate_compare",
            {"license_key": VALID_KEY, "districts": ["강남구", "마포구"], "months": 1},
        )
        closing_calls = polar.count(VALID_KEY)

    assert "Bulk export — Korean public data" in bulk
    assert "Apple Music Korea" in bulk
    assert "Pro license verified" in bulk
    assert "is a Pro tool" not in bulk

    assert first_calls == 1
    assert second_calls == 1, "the second call within the TTL must not re-validate"
    assert closing_calls == 1, "later Pro calls in the session reuse the cached license"

    assert "Bulk export" in bulk_again
    assert "Grant matches" in match
    assert "no open announcement" in match.lower() or "D-" in match
    assert "Apartment price comparison" in compare
    assert "강남구" in compare and "마포구" in compare


@REQUIRES_API_KEY
async def test_environment_key_also_unlocks(polar):
    """A single-tenant hosted instance can bake the key into the environment."""
    env = {**env_for(polar), "POLAR_LICENSE_KEY": VALID_KEY}
    async with mcp_session(**env) as session:
        text = await call_text(
            session, "korea_data_bulk_export", {"domains": ["tourism"], "limit": 2}
        )
    assert "Bulk export" in text
    assert "Korea tourism" in text
