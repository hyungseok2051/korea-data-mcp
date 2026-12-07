"""Shared test setup: import the package from src/ and run the real MCP server."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

REQUIRES_API_KEY = pytest.mark.skipif(
    not (os.environ.get("DATA_GO_KR_API_KEY") or "").strip(),
    reason="DATA_GO_KR_API_KEY is not set; live data.go.kr tests skipped",
)


def server_env(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if value is not None}
    env.setdefault("PYTHONPATH", str(SRC))
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.update({key: str(value) for key, value in overrides.items()})
    return env


@contextlib.asynccontextmanager
async def mcp_session(**overrides: str):
    """Start `python -m korea_data_mcp` over stdio and yield a ClientSession."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "korea_data_mcp"],
        env=server_env(**overrides),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def call_text(session: ClientSession, tool: str, arguments: dict | None = None) -> str:
    result = await session.call_tool(tool, arguments or {})
    failed = getattr(result, "isError", None)
    if failed is None:
        failed = getattr(result, "is_error", False)
    text = "\n".join(
        getattr(part, "text", "") for part in result.content if getattr(part, "text", None)
    )
    if failed:
        raise AssertionError(f"{tool} returned an error: {text}")
    return text


async def tool_names(session: ClientSession) -> list[str]:
    listing = await session.list_tools()
    return [tool.name for tool in listing.tools]
