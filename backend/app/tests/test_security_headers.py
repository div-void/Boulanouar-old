"""Security-headers and trusted-host regression tests.

secure_headers (in app.main) always sets the baseline headers
(X-Content-Type-Options, X-Frame-Options, Referrer-Policy) and, only in
production, the stricter Content-Security-Policy, Permissions-Policy and
HSTS headers. These tests drive the real middleware function directly so
they exercise the actual header logic without needing a live server.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main_module
from app.core.config import settings
from app.api.ratelimit import RateLimitMiddleware
from starlette.responses import JSONResponse


def _call_secure_headers(monkeypatch, *, production: bool, hsts: bool) -> dict[str, str]:
    # is_production / enable_hsts are read-only properties on the Settings
    # model, so they must be patched at the class level with property(...).
    monkeypatch.setattr(type(settings), "is_production", property(lambda self: production))
    monkeypatch.setattr(type(settings), "enable_hsts", property(lambda self: hsts))

    async def call_next(_request):
        return JSONResponse({"status": "ok"})

    captured: dict[str, str] = {}

    async def driver():
        request = SimpleNamespace()
        response = await main_module.secure_headers(request, call_next)
        captured.update(dict(response.headers))

    asyncio.run(driver())
    return captured


def test_baseline_headers_always_present(monkeypatch):
    headers = _call_secure_headers(monkeypatch, production=False, hsts=False)
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_production_adds_csp_and_permissions_policy(monkeypatch):
    headers = _call_secure_headers(monkeypatch, production=True, hsts=False)
    assert "content-security-policy" in headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"


def test_hsts_only_when_enabled(monkeypatch):
    assert "strict-transport-security" not in _call_secure_headers(monkeypatch, production=True, hsts=False)
    assert "strict-transport-security" in _call_secure_headers(monkeypatch, production=True, hsts=True)


# ---------------------------------------------------------------------------
# TrustedHostMiddleware behaviour (tested in isolation, matching main.py's
# conditional registration).
# ---------------------------------------------------------------------------


def _trusted_client(allowed_hosts: list[str], host: str):
    app = FastAPI()

    @app.get("/")
    def root():
        return {"ok": True}

    if allowed_hosts:
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    return TestClient(app, base_url=f"https://{host}", raise_server_exceptions=False)


def test_trusted_host_allows_listed_host():
    client = _trusted_client(["api.example.com"], "api.example.com")
    assert client.get("/").status_code == 200


def test_trusted_host_rejects_unlisted_host():
    # An allowed_hosts filter is only applied when configured.
    if True:
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app = FastAPI()

        @app.get("/")
        def root():
            return {"ok": True}

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["api.example.com"])
        client = TestClient(app, base_url="https://evil.example.com", raise_server_exceptions=False)
        assert client.get("/").status_code == 400


def test_no_trusted_filter_when_empty_config():
    # Matches main.py: hosts-driven registration only when configured.
    client = _trusted_client([], "anything.example.com")
    assert client.get("/").status_code == 200
