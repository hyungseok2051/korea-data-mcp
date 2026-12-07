"""Deployment transport test: the same server over streamable HTTP.

Hosts (Smithery, MCPize, Fly.io, Render) run the container and connect to
``/mcp``; this test starts the process exactly as the Dockerfile does and talks
to it with the standard MCP HTTP client.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_port(port: int, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as sock:
            sock.settimeout(0.5)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.3)
    raise AssertionError(f"server did not listen on port {port} within {timeout}s")


@pytest.mark.asyncio
async def test_streamable_http_transport():
    port = free_port()
    env = {
        **os.environ,
        "PYTHONPATH": str(SRC),
        "MCP_TRANSPORT": "http",
        "MCP_HOST": "127.0.0.1",
        "MCP_PORT": str(port),
        "PORT": str(port),
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "korea_data_mcp"],
        env=env,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        await asyncio.to_thread(wait_for_port, port)
        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = sorted(tool.name for tool in tools.tools)
                assert "korea_kpop_top_charts" in names
                assert len(names) == 7

                result = await session.call_tool("korea_kpop_top_charts", {"limit": 3})
                text = "\n".join(
                    getattr(part, "text", "") for part in result.content if getattr(part, "text", None)
                )
                assert "Apple Music Korea" in text
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
