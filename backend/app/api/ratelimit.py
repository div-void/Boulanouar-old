"""Configurable in-process rate limiting.

A lightweight sliding-window limiter keyed by (client-IP, guarded path
prefix). It exists to blunt brute-force / spam on high-risk public
endpoints (login, refresh, password reset, registration, contact,
invitation redemption) without adding an external infrastructure
dependency (Redis, a third-party ASGI piece, etc.).

Design notes
------------
* In-memory only: suited to a single uvicorn worker. If the deployment runs
  multiple workers, each worker keeps its own window — this still raises the
  cost of an attack but does not give a single global budget. That is an
  acceptable operational trade-off here; a distributed store can replace this
  module later without changing the endpoints it guards.
* Disabled by default (`RATE_LIMIT_ENABLED=false`). Development and the
  hermetic test suite never hit the limiter, so they are never throttled.
  Enable it in production via environment configuration.
* Limits are configurable via settings (requests per window per IP).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP sliding-window limiter for guarded path prefixes.

    Guarded path prefixes are matched against the start of the request path
    (the `/api` prefix is already part of the decoded path). Requests that do
    not match a guarded prefix pass through untouched.
    """

    def __init__(self, app, *, enabled: bool | None = None, requests: int | None = None, window: int | None = None, guarded_prefixes: list[str] | None = None) -> None:
        super().__init__(app)
        self.enabled = settings.rate_limit_enabled if enabled is None else enabled
        self.requests = settings.rate_limit_requests if requests is None else requests
        self.window = settings.rate_limit_window if window is None else window
        # These are the high-risk public/authentication endpoints. They are
        # deliberately narrow: internal authenticated traffic is not throttled.
        self.guarded_prefixes = guarded_prefixes or [
            "/api/auth/login",
            "/api/auth/register",
            "/api/auth/refresh",
            "/api/auth/forgot-password",
            "/api/auth/reset-password",
            "/api/auth/change-password",
            "/api/auth/change-email",
            "/api/auth/email-change/verify",
            "/api/auth/otp",
            "/api/auth/student-onboarding",
            "/api/auth/2fa/",
            "/api/invitations/redeem",
            "/api/registration-requests",
            "/api/certificate-requests",
            "/api/public",
            "/api/contact",
        ]
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _is_guarded(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self.guarded_prefixes)

    def _client_ip(self, request: Request) -> str:
        # Respect X-Forwarded-For only in production behind a trusted proxy;
        # otherwise fall back to the transport peer address.
        client = request.client.host if request.client else "unknown"
        if settings.is_production:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return client

    async def dispatch(self, request: Request, call_next):
        if not self.enabled:
            return await call_next(request)

        path = request.scope.get("path", "")
        if not self._is_guarded(path):
            return await call_next(request)

        key = (self._client_ip(request), path.split("?")[0])
        now = time.monotonic()

        with self._lock:
            queue = self._hits[key]
            # Drop entries older than the window.
            while queue and queue[0] <= now - self.window:
                queue.popleft()
            if len(queue) >= self.requests:
                retry_after = int(self.window - (now - queue[0])) + 1
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please try again shortly."},
                    headers={"Retry-After": str(retry_after)},
                )
            queue.append(now)

        return await call_next(request)
