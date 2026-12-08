"""The data.go.kr relay route (DATA_GO_KR_PROXY_URL + MCP_RELAY_SECRET).

MCPize runs where apis.data.go.kr is unreachable, so portal calls are forwarded
to the operator's Singapore service. Everything else — Apple's chart RSS,
Polar's licence API — must keep going straight to its own host, and with the
two variables unset the server must behave exactly as before.
"""

from __future__ import annotations

import httpx
import pytest

from korea_data_mcp import config, http

RELAY = "https://korea-public-data-api.onrender.com/internal/data-go-kr"
SECRET = "0123456789abcdef0123456789abcdef"


class RecordingClient:
    """Stands in for httpx.AsyncClient and records what was asked of it."""

    is_closed = False

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.calls: list[tuple[str, str, dict]] = []

    async def request(self, method: str, url: str, **kwargs):  # noqa: ANN003
        self.calls.append((method, url, kwargs))
        return self.response


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_PROXY_URL", RELAY)
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    return monkeypatch


def _install(monkeypatch, client: RecordingClient) -> RecordingClient:
    monkeypatch.setattr(http, "client", lambda: client)
    return client


def test_route_stays_off_without_the_secret(monkeypatch):
    """The URL has a built-in default; the secret is what turns the relay on."""
    monkeypatch.delenv("DATA_GO_KR_PROXY_URL", raising=False)
    monkeypatch.delenv("MCP_RELAY_SECRET", raising=False)
    url = "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
    assert config.data_go_kr_proxy_url() == config.DEFAULT_RELAY_URL
    assert http.portal_route(url) is None
    assert config.relay_enabled() is False
    assert config.http_timeout() == config.HTTP_TIMEOUT_SECONDS
    assert config.upstream_budget() == config.UPSTREAM_BUDGET_SECONDS

    monkeypatch.setenv("DATA_GO_KR_PROXY_URL", RELAY)
    assert http.portal_route(url) is None  # a URL alone relays nothing


def test_portal_calls_go_through_the_relay_with_the_secret(relay):
    fake = _install(relay, RecordingClient(httpx.Response(200, json={"ok": True})))

    async def run():
        return await http.get_json(
            "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02",
            {"serviceKey": "", "page": 1, "perPage": 100, "returnType": "json"},
        )

    import asyncio

    payload = asyncio.run(run())
    assert payload == {"ok": True}

    method, url, kwargs = fake.calls[0]
    assert method == "GET"
    assert url == (
        f"{RELAY}/B552735/kisedKstartupService02/getAnnouncementInformation02"
    )
    assert kwargs["headers"]["X-MCP-Relay-Secret"] == SECRET
    # The relay injects the portal key, so an empty one is not forwarded.
    assert kwargs["params"] == {"page": 1, "perPage": 100, "returnType": "json"}


def test_a_callers_own_portal_key_is_kept(relay):
    fake = _install(relay, RecordingClient(httpx.Response(200, text="<response/>")))

    import asyncio

    asyncio.run(
        http.get_text(
            "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev",
            {"serviceKey": "caller-key", "LAWD_CD": "11680"},
        )
    )
    _, url, kwargs = fake.calls[0]
    assert url.startswith(f"{RELAY}/1613000/RTMSDataSvcAptTradeDev/")
    assert kwargs["params"]["serviceKey"] == "caller-key"


def test_other_hosts_are_never_rewritten(relay):
    fake = _install(relay, RecordingClient(httpx.Response(200, json={"feed": {}})))

    import asyncio

    asyncio.run(http.get_json("https://rss.marketingtools.apple.com/api/v2/kr/music/most-played/10/songs.json"))
    _, url, kwargs = fake.calls[0]
    assert url.startswith("https://rss.marketingtools.apple.com/")
    assert "headers" not in kwargs or "X-MCP-Relay-Secret" not in kwargs["headers"]


def test_relay_raises_the_timeouts_but_stays_inside_the_host_idle_limit(relay):
    assert config.http_timeout() == config.RELAY_HTTP_TIMEOUT_SECONDS == 15.0
    assert config.upstream_budget() == config.RELAY_UPSTREAM_BUDGET_SECONDS == 55.0
    worst = config.http_timeout() * config.HTTP_MAX_ATTEMPTS
    assert worst == 30.0
    assert worst < config.upstream_budget() < 150
    assert config.BULK_UPSTREAM_BUDGET_SECONDS < 150


def test_a_host_without_a_key_still_serves_portal_tools_through_the_relay(relay):
    """The MCPize deployment holds no portal key; the relay supplies it."""
    assert config.data_api_key() == ""
    assert config.portal_available() is True


def test_no_key_and_no_relay_reports_the_key_is_missing(monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_PROXY_URL", raising=False)
    monkeypatch.delenv("MCP_RELAY_SECRET", raising=False)
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    assert config.portal_available() is False


def test_relay_failure_is_reported_against_the_relay_host(relay):
    class Failing:
        is_closed = False

        async def request(self, *args, **kwargs):  # noqa: ANN002, ANN003
            raise httpx.ConnectError("connection refused", request=None)

    _install(relay, Failing())

    import asyncio

    with pytest.raises(http.ApiError) as caught:
        asyncio.run(http.get_json("https://apis.data.go.kr/B552735/x/getY"))
    assert "korea-public-data-api.onrender.com" in str(caught.value)
