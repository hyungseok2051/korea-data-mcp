"""Runtime configuration.

Every value is read from the environment at call time so that a host can
inject secrets per session (Docker, Smithery, MCPize, Claude Desktop) without
the module being re-imported.

The data.go.kr service key is never logged, echoed in a tool response, or
written to disk by this server.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_local_env() -> None:
    """Load a local .env for `python -m korea_data_mcp` sessions, if present."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # dotenv is a convenience, not a requirement
        return
    for candidate in (Path.cwd() / ".env", PROJECT_ROOT / ".env"):
        if candidate.is_file():
            load_dotenv(candidate, override=False)
            return


_load_local_env()


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
SERVER_NAME = "korea-data-mcp"
SERVER_VERSION = "1.0.0"
USER_AGENT = f"korea-data-mcp/{SERVER_VERSION}"

# Upstream budget. data.go.kr answers in well under a second from Korea, but a
# cold connection from a US host can stall; the old 30s x 3 retries let one
# unreachable call run 90s+ and multi-request tools blow past the host's 150s
# idle timeout without ever answering. One attempt plus one retry (a timed-out
# request costs 10s, not 30s), and every tool call carries a hard deadline, so
# a slow portal still gets a clean error inside a client's own timeout.
#
# When this server reaches the portal through the Singapore relay
# (DATA_GO_KR_PROXY_URL + MCP_RELAY_SECRET), each attempt gets 15s instead of
# 10s because the relay host may be asleep and take a few seconds to wake.
HTTP_TIMEOUT_SECONDS = 10.0
RELAY_HTTP_TIMEOUT_SECONDS = 15.0
HTTP_MAX_ATTEMPTS = 2
UPSTREAM_BUDGET_SECONDS = 45.0  # one free/Pro tool call
RELAY_UPSTREAM_BUDGET_SECONDS = 55.0  # same call, through the relay
BULK_UPSTREAM_BUDGET_SECONDS = 75.0  # korea_data_bulk_export walks four feeds
CACHE_WAIT_TIMEOUT_SECONDS = 20.0  # waiting on another request's refresh


# --------------------------------------------------------------------------- #
# data.go.kr relay
#
# MCPize runs on US Cloud Run, where apis.data.go.kr's TCP is blocked. The
# operator's Singapore service (korea-public-data-api.onrender.com) reaches the
# portal, so portal calls can be forwarded there instead. The relay is used
# only when MCP_RELAY_SECRET is set; without it the server calls the portal
# directly, exactly as before.
# --------------------------------------------------------------------------- #
DEFAULT_RELAY_URL = "https://korea-public-data-api.onrender.com/internal/data-go-kr"
def data_go_kr_proxy_url() -> str:
    """Base URL of the relay.

    Defaults to the operator's Singapore relay, so a host that can only hold
    one secret (MCPize Free) needs nothing but MCP_RELAY_SECRET. Set
    DATA_GO_KR_PROXY_URL to point at another relay instead.
    """
    return (_env("DATA_GO_KR_PROXY_URL") or DEFAULT_RELAY_URL).rstrip("/")


def mcp_relay_secret() -> str:
    """Shared secret sent to the relay as X-MCP-Relay-Secret."""
    return _env("MCP_RELAY_SECRET")


def relay_enabled() -> bool:
    """True when portal traffic should go through the relay."""
    return bool(data_go_kr_proxy_url() and mcp_relay_secret())


def http_timeout() -> float:
    """Per-attempt upstream timeout (seconds)."""
    return RELAY_HTTP_TIMEOUT_SECONDS if relay_enabled() else HTTP_TIMEOUT_SECONDS


def upstream_budget() -> float:
    """Total upstream time one tool call may spend (seconds)."""
    return RELAY_UPSTREAM_BUDGET_SECONDS if relay_enabled() else UPSTREAM_BUDGET_SECONDS


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
def data_api_key() -> str:
    """data.go.kr OpenAPI key (free sign-up, one key covers every dataset)."""
    return _env("DATA_GO_KR_API_KEY")

def portal_available() -> bool:
    """True when portal data can be read — by direct key or through the relay."""
    return bool(data_api_key() or relay_enabled())


# Apple Music Marketing Tools RSS — public, no key required.
APPLE_RSS_BASE = "https://rss.marketingtools.apple.com/api/v2"
APPLE_COUNTRY = "kr"
APPLE_ALLOWED_LIMITS = (10, 25, 50, 100)

# K-Startup 지원사업 공고 (dataset 15125364)
KSTARTUP_ENDPOINTS = (
    "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02",
    "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01",
)
# 기업마당 지원사업 공고 (dataset 15157820)
BIZINFO_ENDPOINT = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
# 국토교통부 아파트 매매 실거래가 (dataset 15126468)
APT_TRADE_ENDPOINT = (
    "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
)
# 소상공인시장진흥공단 상가(상권)정보 (dataset 15012005)
STORE_ENDPOINT = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInDong"
# 한국관광공사 영문 관광정보 (dataset 15101753)
TOUR_ENDPOINTS = (
    "https://apis.data.go.kr/B551011/EngService2/areaBasedList2",
    "https://apis.data.go.kr/B551011/EngService1/areaBasedList1",
)
TOUR_SEARCH_ENDPOINTS = (
    "https://apis.data.go.kr/B551011/EngService2/searchKeyword2",
    "https://apis.data.go.kr/B551011/EngService1/searchKeyword1",
)

# Cache lifetimes (seconds) — keeps public-data quota use low.
CACHE_TTL = {
    "charts": 300,
    "grants": 600,
    "realestate": 900,
    "tourism": 900,
}


# --------------------------------------------------------------------------- #
# Polar.sh licensing
# --------------------------------------------------------------------------- #
def polar_api_base() -> str:
    return _env("POLAR_API_BASE", "https://api.polar.sh").rstrip("/")


def polar_organization_id() -> str:
    return _env("POLAR_ORGANIZATION_ID")


def polar_benefit_id() -> str:
    return _env("POLAR_BENEFIT_ID")


def polar_license_key() -> str:
    """Server-wide key, for a single-tenant hosted instance."""
    return _env("POLAR_LICENSE_KEY")


def upgrade_url() -> str:
    """Checkout link shown in the free-tier upgrade message."""
    return _env(
        "POLAR_CHECKOUT_URL",
        "https://buy.polar.sh/polar_cl_8bUztRZ4qehVnn4MhW7NiFTNXdsD9C7btllrn1ADUpc",
    )


PRO_PRICE = "$15/month"
