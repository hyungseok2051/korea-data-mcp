"""Regenerate the sample tool outputs under tests/outputs/.

Runs the real MCP server over stdio against live public data and the local
Polar.sh mock, so the files in ``tests/outputs/`` always match the current code.

    DATA_GO_KR_API_KEY=... PYTHONPATH=src:tests python tests/render_samples.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

from conftest import call_text, mcp_session  # noqa: E402
from mock_polar import VALID_KEY, start_mock_polar  # noqa: E402

OUT = HERE / "outputs"


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    polar = start_mock_polar()
    env = {
        "POLAR_API_BASE": polar.base_url,
        "POLAR_ORGANIZATION_ID": "00000000-0000-4000-8000-000000000000",
    }
    try:
        async with mcp_session(**env) as session:
            samples = {
                "free_kpop_charts": ("korea_kpop_top_charts", {"limit": 10}),
                "free_startup_grants": ("korea_startup_grants_search", {"limit": 5}),
                "free_realestate_trades": (
                    "korea_realestate_trades",
                    {"region": "강남구", "limit": 5, "include_commercial": True},
                ),
                "free_tourism_search": (
                    "korea_tourism_search",
                    {"region": "서울", "content_type": "festival", "limit": 5},
                ),
                "pro_bulk_export": (
                    "korea_data_bulk_export",
                    {"license_key": VALID_KEY, "limit": 4},
                ),
                "pro_grants_match": (
                    "korea_startup_grants_match",
                    {"license_key": VALID_KEY, "region": "서울", "limit": 6},
                ),
                "pro_realestate_compare": (
                    "korea_realestate_compare",
                    {
                        "license_key": VALID_KEY,
                        "districts": ["강남구", "서초구", "마포구"],
                        "months": 3,
                    },
                ),
                "pro_blocked_no_key": ("korea_data_bulk_export", {"limit": 3}),
            }
            for name, (tool, arguments) in samples.items():
                text = await call_text(session, tool, arguments)
                (OUT / f"{name}.md").write_text(text + "\n", encoding="utf-8")
                print(f"wrote {name}.md ({len(text)} chars)")
    finally:
        polar.stop()


if __name__ == "__main__":
    if not os.environ.get("DATA_GO_KR_API_KEY"):
        sys.exit("DATA_GO_KR_API_KEY is required")
    asyncio.run(main())
