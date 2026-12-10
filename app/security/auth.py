"""Authentication and rate limiting.

The tenant is derived from the presented key, never from a request field. A
caller that sends ``tenant_id`` in the body is ignored: the value it can act as
comes only from the credential.
"""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Header, HTTPException, Request, status

from app.core.config import get_settings


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    key_fingerprint: str


def _constant_time_match(presented: str, configured: dict[str, str]) -> str | None:
    """Return the tenant for `presented`, comparing every key without early exit.

    A plain dict lookup leaks timing information about which prefix matched. The
    key space is small, so comparing all entries is cheap and removes the signal.
    """
    matched: str | None = None
    presented_bytes = presented.encode("utf-8")
    for key, tenant in configured.items():
        if hmac.compare_digest(presented_bytes, key.encode("utf-8")):
            matched = tenant
    return matched


async def require_principal(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
    authorization: str | None = Header(default=None),
) -> Principal:
    """Resolve the caller to a tenant, or refuse the request."""
    settings = get_settings()
    configured = settings.parsed_api_keys()

    token = x_api_key
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not configured:
        if settings.is_production:
            # validate_runtime() already refused to start; this is defence in depth.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="service_misconfigured",
            )
        if not settings.allow_anonymous:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="service_misconfigured",
            )
        return Principal(tenant_id="anonymous", key_fingerprint="none")

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing_api_key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    tenant = _constant_time_match(token, configured)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_api_key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    fingerprint = hmac.new(
        b"ocr-fingerprint", token.encode("utf-8"), "sha256"
    ).hexdigest()[:12]
    request.state.principal = Principal(tenant_id=tenant, key_fingerprint=fingerprint)
    return Principal(tenant_id=tenant, key_fingerprint=fingerprint)


class SlidingWindowLimiter:
    """Per-tenant request counter.

    In-process only. Behind more than one worker each process keeps its own
    window, so the effective limit is ``workers * limit``. A shared counter
    (Redis) would be needed to enforce it globally; that is documented as a
    known limit rather than papered over.
    """

    def __init__(self, limit_per_minute: int) -> None:
        self.limit = limit_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, identity: str) -> None:
        now = time.monotonic()
        window = self._hits[identity]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.limit:
            retry_after = max(1, int(60 - (now - window[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="rate_limited",
                headers={"Retry-After": str(retry_after)},
            )
        window.append(now)


_limiter: SlidingWindowLimiter | None = None


def get_limiter() -> SlidingWindowLimiter:
    global _limiter
    if _limiter is None:
        _limiter = SlidingWindowLimiter(get_settings().rate_limit_per_minute)
    return _limiter


def reset_limiter() -> None:
    global _limiter
    _limiter = None
