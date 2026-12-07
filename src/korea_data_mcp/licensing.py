"""Polar.sh license-key gating for the Pro tools.

A Pro tool never raises when the caller is unlicensed: it answers with a short
explanation and the upgrade link, so an agent can relay it instead of showing a
stack trace.

Validation uses Polar's public customer-portal endpoint
(``POST /v1/customer-portal/license-keys/validate``, no access token needed).
``organization_id`` must be set by the server operator so a key from another
Polar store cannot unlock this server. A 200 is valid, a 404 is not, anything
else (network, 5xx) fails closed and is retried after a short back-off.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from typing import Any

from . import config
from .http import post_json, scrub

VALIDATION_PATH = "/v1/customer-portal/license-keys/validate"

VALID_TTL = 600.0
INVALID_TTL = 120.0
UNVERIFIED_TTL = 30.0


@dataclass
class LicenseState:
    licensed: bool
    reason: str  # ok | missing | invalid | unverified | not_configured
    detail: str = ""
    expires_at: str | None = None
    customer_id: str | None = None
    cached: bool = False

    @property
    def key_hint(self) -> str:
        return ""


_cache: dict[str, tuple[float, LicenseState]] = {}
_lock = asyncio.Lock()


def _cache_key(key: str, organization_id: str) -> str:
    digest = hashlib.sha256(f"{organization_id}:{key}".encode("utf-8")).hexdigest()
    return digest[:32]


def reset_cache() -> None:
    _cache.clear()


def _from_cache(cache_key: str) -> LicenseState | None:
    entry = _cache.get(cache_key)
    if entry is None:
        return None
    expires_at, state = entry
    if expires_at < time.monotonic():
        _cache.pop(cache_key, None)
        return None
    return LicenseState(**{**state.__dict__, "cached": True})


def _store(cache_key: str, state: LicenseState) -> None:
    ttl = VALID_TTL if state.licensed else (INVALID_TTL if state.reason == "invalid" else UNVERIFIED_TTL)
    _cache[cache_key] = (time.monotonic() + ttl, state)


async def verify(license_key: str | None = None) -> LicenseState:
    """Return whether this call may use the Pro tools."""
    key = (license_key or config.polar_license_key() or "").strip()
    if not key:
        return LicenseState(
            licensed=False,
            reason="missing",
            detail="No Polar license key was provided.",
        )

    organization_id = config.polar_organization_id()
    if not organization_id:
        return LicenseState(
            licensed=False,
            reason="not_configured",
            detail=(
                "This server instance is not connected to a Polar.sh store yet "
                "(POLAR_ORGANIZATION_ID is unset on the host), so Pro access cannot be verified."
            ),
        )

    cache_key = _cache_key(key, organization_id)
    cached = _from_cache(cache_key)
    if cached is not None:
        return cached

    async with _lock:
        cached = _from_cache(cache_key)
        if cached is not None:
            return cached

        body: dict[str, Any] = {"key": key, "organization_id": organization_id}
        if config.polar_benefit_id():
            body["benefit_id"] = config.polar_benefit_id()

        try:
            status, payload = await post_json(
                config.polar_api_base() + VALIDATION_PATH,
                body,
                headers={"Accept": "application/json"},
            )
        except Exception as exc:  # network failure: fail closed, retry soon
            state = LicenseState(
                licensed=False,
                reason="unverified",
                detail=f"Polar.sh could not be reached right now ({scrub(exc)[:160]}).",
            )
            _store(cache_key, state)
            return state

        if status == 200 and isinstance(payload, dict):
            key_status = str(payload.get("status") or "granted").lower()
            if key_status in {"granted", "active"}:
                state = LicenseState(
                    licensed=True,
                    reason="ok",
                    detail="License key verified with Polar.sh.",
                    expires_at=payload.get("expires_at"),
                    customer_id=payload.get("customer_id"),
                )
            else:
                state = LicenseState(
                    licensed=False,
                    reason="invalid",
                    detail=f"The license key is not active (status: {key_status}).",
                )
        elif status in {400, 401, 403, 404, 422}:
            detail = payload.get("detail") if isinstance(payload, dict) else None
            state = LicenseState(
                licensed=False,
                reason="invalid",
                detail=f"The license key was rejected by Polar.sh ({scrub(detail) if detail else f'HTTP {status}'}).",
            )
        else:
            state = LicenseState(
                licensed=False,
                reason="unverified",
                detail=f"Polar.sh answered HTTP {status}; Pro access could not be verified.",
            )

        _store(cache_key, state)
        return state


def upgrade_message(tool_name: str, state: LicenseState) -> str:
    """The friendly free-tier answer for an unlicensed Pro call."""
    lines = [f"### {tool_name} is a Pro tool", ""]
    if state.reason == "missing":
        lines.append(
            "No license key was found, so this call was answered as a free user. "
            f"Pro unlocks this tool and the other two Pro tools for {config.PRO_PRICE}."
        )
    elif state.reason == "not_configured":
        lines.append(state.detail)
        lines.append(
            "As a server instance this is expected until the operator connects a Polar.sh store."
        )
    elif state.reason == "unverified":
        lines.append(f"{state.detail} Nothing was charged; try again in a minute.")
    else:
        lines.append(f"{state.detail} Pro access was not granted for this key.")

    lines += [
        "",
        "**Included in Pro ($15/month):**",
        "- `korea_data_bulk_export` — up to 100 rows per domain across all four data sets",
        "- `korea_startup_grants_match` — eligibility filter with deadline-first ordering",
        "- `korea_realestate_compare` — side-by-side district price comparison",
        "",
        "**Free tools you can use right now:**",
        "- `korea_kpop_top_charts` — Apple Music Korea real-time chart",
        "- `korea_startup_grants_search` — newest startup/SME grant announcements",
        "- `korea_realestate_trades` — apartment sale prices + commercial mix",
        "- `korea_tourism_search` — official English tourism & festival data",
        "",
        f"Upgrade: {config.upgrade_url()}",
        "",
        "_Pass the key as the `license_key` argument of the Pro tool, or set `POLAR_LICENSE_KEY` "
        "on the server._",
    ]
    return "\n".join(lines)
