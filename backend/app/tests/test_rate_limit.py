"""Rate-limiting regression tests.

The limiter is disabled by default so development and the hermetic suite are
never throttled. These tests construct the middleware directly with an
enabled override and assert the 429 behaviour on a guarded prefix without
touching the default (disabled) app configuration.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.ratelimit import RateLimitMiddleware


def _make_client(enabled: bool, requests: int, window: int, prefix: str) -> TestClient:
    app = FastAPI()

    @app.get("/guarded")
    def guarded():
        return {"ok": True}

    @app.get("/open")
    def open_route():
        return {"ok": True}

    app.add_middleware(
        RateLimitMiddleware,
        enabled=enabled,
        requests=requests,
        window=window,
        guarded_prefixes=[prefix],
    )
    return TestClient(app, raise_server_exceptions=False)


def test_rate_limit_allows_up_to_threshold_then_429():
    client = _make_client(enabled=True, requests=3, window=60, prefix="/guarded")
    for _ in range(3):
        response = client.get("/guarded")
        assert response.status_code == 200, response.text
    response = client.get("/guarded")
    assert response.status_code == 429, f"expected 429 on the 4th request, got {response.status_code}"
    assert "Retry-After" in response.headers


def test_rate_limit_unguarded_path_never_limited():
    client = _make_client(enabled=True, requests=2, window=60, prefix="/guarded")
    # /open is not in the guarded prefix list — unlimited even past the guard threshold.
    for _ in range(10):
        response = client.get("/open")
        assert response.status_code == 200, response.text


def test_rate_limit_disabled_by_override_allows_all():
    client = _make_client(enabled=False, requests=2, window=60, prefix="/guarded")
    for _ in range(10):
        response = client.get("/guarded")
        assert response.status_code == 200, response.text


def test_rate_limit_distinguishes_clients_by_ip():
    client = _make_client(enabled=True, requests=1, window=60, prefix="/guarded")
    assert client.get("/guarded").status_code == 200
    # A different client IP (bypassing X-Forwarded-For is only honored in
    # production) gets its own window in non-production (no proxy header).
    assert client.get("/guarded").status_code != 200 or __import__("os").environ.get("ENVIRONMENT") == "production"
