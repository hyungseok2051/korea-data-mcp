"""Pro access for MCPize subscribers: the gateway's X-MCPize-* headers.

MCPize hosts this server and sells the Pro tools as Pro/Team subscriptions.
The gateway adds ``X-MCPize-Subscription-ID`` to a request only when the caller
subscribed to this server, and clients cannot set ``X-MCPize-*`` themselves, so
its presence is the entitlement. These tests cover the header reading, the
licence decision, and the real streamable-HTTP path from header to tool.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from korea_data_mcp import licensing, server
from test_http_transport import free_port, wait_for_port

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

SUBSCRIBED = {
    "X-MCPize-User-ID": "usr_01HX9",
    "X-MCPize-Server-ID": "srv_01HX9",
    "X-MCPize-Subscription-ID": "sub_01HX9",
}


# --------------------------------------------------------------------------- #
# Header -> licence decision
# --------------------------------------------------------------------------- #
def test_subscription_header_licenses_the_call():
    state = licensing.mcpize_state(
        {"x-mcpize-subscription-id": "sub_01HX9", "x-mcpize-user-id": "usr_01HX9"}
    )
    assert state is not None
    assert state.licensed is True
    assert state.reason == "mcpize"
    assert state.customer_id == "usr_01HX9"


def test_header_names_are_case_insensitive():
    state = licensing.mcpize_state({"X-MCPize-Subscription-ID": "sub_01HX9"})
    assert state is not None and state.licensed
    assert state.customer_id is None  # no user id, still licensed


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {},
        {"x-mcpize-subscription-id": ""},
        {"x-mcpize-subscription-id": "   "},
        {"x-mcpize-user-id": "usr_01HX9"},  # signed in, not subscribed
        {"x-mcpize-server-id": "srv_01HX9"},
    ],
)
def test_no_subscription_header_means_no_mcpize_licence(headers):
    assert licensing.mcpize_state(headers) is None


async def test_subscription_beats_a_missing_polar_key(monkeypatch):
    monkeypatch.delenv("POLAR_LICENSE_KEY", raising=False)
    monkeypatch.delenv("POLAR_ORGANIZATION_ID", raising=False)
    state = await licensing.verify("", {"x-mcpize-subscription-id": "sub_01HX9"})
    assert state.licensed is True
    assert state.reason == "mcpize"


async def test_signed_in_without_subscription_gets_an_explanation(monkeypatch):
    monkeypatch.delenv("POLAR_LICENSE_KEY", raising=False)
    monkeypatch.delenv("POLAR_ORGANIZATION_ID", raising=False)
    headers = {"x-mcpize-user-id": "usr_01HX9"}
    state = await licensing.verify("", headers)
    assert state.licensed is False
    assert state.reason == "missing"

    text = licensing.upgrade_message("korea_data_bulk_export", state, headers)
    assert "korea_data_bulk_export is a Pro tool" in text
    assert "no subscription to this server" in text
    assert "Upgrade: https://" in text


async def test_no_gateway_headers_keeps_the_plain_message(monkeypatch):
    monkeypatch.delenv("POLAR_LICENSE_KEY", raising=False)
    state = await licensing.verify("", {})
    text = licensing.upgrade_message("korea_realestate_compare", state, {})
    assert "MCPize:" not in text


@pytest.mark.parametrize("shape", ["mcp2", "mcp1", "none", "empty"])
def test_request_headers_from_either_sdk_shape(shape):
    class Request:  # Starlette-style request carried in mcp 1.x
        headers = {"X-MCPize-Subscription-ID": "sub_01HX9"}

    class Ctx1:
        request_context = type("RC", (), {"request": Request()})()

    class Ctx2:  # mcp 2.x Context.headers
        headers = {"X-MCPize-Subscription-ID": "sub_01HX9"}

    if shape == "mcp2":
        assert server._request_headers(Ctx2()) == {"x-mcpize-subscription-id": "sub_01HX9"}
    elif shape == "mcp1":
        assert server._request_headers(Ctx1()) == {"x-mcpize-subscription-id": "sub_01HX9"}
    elif shape == "none":
        assert server._request_headers(None) == {}
    else:
        assert server._request_headers(object()) == {}


# --------------------------------------------------------------------------- #
# The real transport: header in -> tool answers as a subscriber
# --------------------------------------------------------------------------- #
def _server_env(port: int) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if value is not None}
    env.update(
        {
            "PYTHONPATH": str(SRC),
            "PYTHONUNBUFFERED": "1",
            "MCP_TRANSPORT": "http",
            "MCP_HOST": "127.0.0.1",
            "MCP_PORT": str(port),
            "PORT": str(port),
            "POLAR_LICENSE_KEY": "",
            "POLAR_API_BASE": "http://127.0.0.1:9/never",  # any Polar call fails fast
        }
    )
    env.pop("DATA_GO_KR_API_KEY", None)  # keep the test offline
    return env


async def _call_bulk_export(headers: dict[str, str] | None) -> str:
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "korea_data_mcp"],
        env=_server_env(port),
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        await asyncio.to_thread(wait_for_port, port)
        async with httpx.AsyncClient(headers=headers or {}) as client:
            async with streamable_http_client(
                f"http://127.0.0.1:{port}/mcp", http_client=client
            ) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool("korea_data_bulk_export", {"limit": 3})
                    return "\n".join(
                        getattr(part, "text", "")
                        for part in result.content
                        if getattr(part, "text", None)
                    )
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.mark.asyncio
async def test_subscriber_reaches_the_tool_over_http():
    text = await _call_bulk_export(SUBSCRIBED)
    assert "is a Pro tool" not in text
    # Licensed, so the call moved past the gate to the data source check.
    assert "data.go.kr API key not configured" in text


@pytest.mark.asyncio
async def test_anonymous_caller_is_still_free_over_http():
    text = await _call_bulk_export(None)
    assert "korea_data_bulk_export is a Pro tool" in text
    assert "Upgrade: https://" in text
