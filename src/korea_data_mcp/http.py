"""HTTP helpers shared by every data source.

All outbound calls go through :func:`get_json` / :func:`get_text` so that
retries, timeouts, the data.go.kr error envelope and secret scrubbing live in
one place.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from . import config

# httpx logs every request URL at INFO level, and a data.go.kr URL carries the
# service key in its query string. Keep third-party HTTP logs at WARNING so a key
# can never reach a log file, a client's stderr, or a host's log viewer.
for _logger_name in ("httpx", "httpcore", "httpx2", "httpx2._client"):
    logging.getLogger(_logger_name).setLevel(logging.WARNING)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?82[-\s]?)?0?\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)"
)


class ApiError(RuntimeError):
    """Upstream refused the request or returned an error envelope."""


class UpstreamTimeout(ApiError):
    """Upstream did not answer inside the time a tool call may spend."""


# A tool call sets one hard deadline; every outbound request is capped by the
# time that is left of it, so a chain of slow calls cannot add up to a hang.
_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "korea_data_upstream_deadline", default=None
)


@asynccontextmanager
async def time_budget(seconds: float | None = None) -> AsyncIterator[None]:
    """Cap the total upstream time this task (and its children) may spend."""
    span = config.upstream_budget() if seconds is None else seconds
    token = _deadline.set(time.monotonic() + max(0.0, float(span)))
    try:
        yield
    finally:
        _deadline.reset(token)


def time_left() -> float | None:
    """Seconds left in the current tool call's upstream budget (None = open)."""
    end = _deadline.get()
    return None if end is None else end - time.monotonic()


_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=config.http_timeout(),
            headers={"User-Agent": config.USER_AGENT},
            follow_redirects=True,
        )
    return _client


async def aclose() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def scrub(text: Any) -> str:
    """Remove anything secret from text before it can reach a tool response.

    data.go.kr echoes the full request URL in some error messages, which would
    otherwise leak the service key into a chat transcript.
    """
    value = str(text or "")
    key = config.data_api_key()
    if key:
        value = value.replace(key, "***")
    value = re.sub(r"(serviceKey=)[^&\s]+", r"\1***", value)
    return value


def strip_contacts(text: Any) -> str:
    """Drop e-mail addresses and phone numbers from free-text fields."""
    value = _EMAIL_RE.sub(" ", str(text or ""))
    value = _PHONE_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip(" ,;/·-")


def _retryable(status: int) -> bool:
    return status in {408, 425, 429, 500, 502, 503, 504}


# --------------------------------------------------------------------------- #
# data.go.kr relay
#
# This host may sit where the portal's TCP is blocked (MCPize on US Cloud Run).
# When the operator sets DATA_GO_KR_PROXY_URL and MCP_RELAY_SECRET, every call
# to apis.data.go.kr is sent to the relay instead — same path and query, plus
# the shared secret — and the relay adds the portal service key. Calls to any
# other host (Apple's chart RSS, Polar's licence API) are never rewritten.
# --------------------------------------------------------------------------- #
_PORTAL_HOSTS = {"apis.data.go.kr", "www.data.go.kr"}


def portal_route(url: str) -> tuple[str, dict[str, str]] | None:
    """Return ``(relay_url, headers)`` for a portal URL, or None."""
    base = config.data_go_kr_proxy_url()
    secret = config.mcp_relay_secret()
    if not base or not secret:
        return None
    parts = urlsplit(url)
    if parts.netloc.lower() not in _PORTAL_HOSTS:
        return None
    path = parts.path.lstrip("/")
    if not path:
        return None
    return f"{base}/{path}", {"X-MCP-Relay-Secret": secret}


def _without_empty_key(params: Any) -> Any:
    """Drop an empty serviceKey so the relay can inject the operator's own."""
    if not isinstance(params, dict):
        return params
    cleaned = {
        name: value
        for name, value in params.items()
        if not (str(name).lower() == "servicekey" and not str(value or "").strip())
    }
    return cleaned


async def _request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    target = url
    headers = dict(kwargs.pop("headers", None) or {})
    route = portal_route(url)
    if route is not None:
        target, relay_headers = route
        headers.update(relay_headers)
        if "params" in kwargs:
            kwargs["params"] = _without_empty_key(kwargs["params"])
    if headers:
        kwargs["headers"] = headers

    last_error: Exception | None = None
    for attempt in range(config.HTTP_MAX_ATTEMPTS):
        # Never start a request the tool call has no time left to finish.
        left = time_left()
        timeout = config.http_timeout()
        if left is not None:
            if left <= 1.0:
                raise UpstreamTimeout(
                    f"{_host(target)} did not answer in time (public-data portal slow "
                    "or unreachable from this host)"
                )
            timeout = min(timeout, max(1.0, left))
        try:
            response = await client().request(method, target, timeout=timeout, **kwargs)
            if response.status_code < 400:
                return response
            if not _retryable(response.status_code):
                raise ApiError(
                    f"{_host(target)} answered HTTP {response.status_code}: "
                    f"{scrub(response.text[:300])}"
                )
            last_error = ApiError(
                f"{_host(target)} answered HTTP {response.status_code}"
            )
        except httpx.TimeoutException:
            last_error = UpstreamTimeout(
                f"{_host(target)} did not answer within {timeout:.0f}s (public-data "
                "portal slow or unreachable from this host)"
            )
        except httpx.TransportError as exc:
            last_error = ApiError(f"{_host(target)} could not be reached: {scrub(exc)}")
        if attempt + 1 < config.HTTP_MAX_ATTEMPTS and (time_left() or timeout) > 1.0:
            await asyncio.sleep(0.6 * (2**attempt))
    raise last_error or ApiError(f"{_host(target)} request failed")


def _host(url: str) -> str:
    return urlsplit(url).netloc or url


def _portal_error(payload: Any) -> str | None:
    """Detect data.go.kr's error envelopes."""
    if not isinstance(payload, dict):
        return None
    header = (payload.get("OpenAPI_ServiceResponse") or {}).get("cmmMsgHeader")
    if isinstance(header, dict):
        code = str(header.get("returnReasonCode") or "")
        message = header.get("errMsg") or header.get("returnAuthMsg") or "unknown error"
        return f"{message} (code {code})"
    response = payload.get("response")
    if isinstance(response, dict):
        head = response.get("header") or {}
        code = str(head.get("resultCode") or "")
        if code and code not in {"00", "000", "0000"}:
            return f"{head.get('resultMsg') or 'unknown error'} (code {code})"
    head = payload.get("header")
    if isinstance(head, dict) and "resultCode" in head:
        code = str(head.get("resultCode") or "")
        if code and code not in {"00", "000", "0000"}:
            return f"{head.get('resultMsg') or 'unknown error'} (code {code})"
    return None


async def get_text(url: str, params: dict[str, Any] | None = None) -> str:
    response = await _request("GET", url, params=params)
    return response.text


async def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    response = await _request("GET", url, params=params)
    try:
        payload = response.json()
    except ValueError as exc:
        raise ApiError(f"{_host(url)} returned a non-JSON body") from exc
    error = _portal_error(payload)
    if error:
        raise ApiError(f"{_host(url)}: {scrub(error)}")
    return payload


async def post_json(
    url: str,
    body: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    """POST once (no retry) and return ``(status, payload)``.

    Used for license validation where the HTTP status itself is the answer and a
    retry would burn the caller's activation quota.
    """
    response = await client().post(url, json=body, headers=headers or {})
    try:
        payload = response.json()
    except ValueError:
        payload = {"detail": scrub(response.text[:300])}
    return response.status_code, payload


def mask_url(url: str) -> str:
    """Log-safe URL with query values replaced (defence in depth)."""
    parts = urlsplit(url)
    pairs = [(k, "***" if k.lower() in {"servicekey", "key"} else v) for k, v in parse_qsl(parts.query)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), ""))
