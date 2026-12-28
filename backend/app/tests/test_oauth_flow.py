"""Hermetic OAuth flow tests.

No network, no database: the Google token exchange and identity fetch are
monkeypatched at the app boundary, and the SQLAlchemy session is replaced by
a minimal fake that understands the exact statements the OAuth code issues.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from jose import JWTError, jwt

from app.api.routes import auth as auth_module
from app.api.routes.auth import (
    GOOGLE_TOKEN_URL,
    STATE_COOKIE,
    GoogleIdentity,
    _create_oauth_state,
    _frontend_redirect,
    _read_oauth_state,
    _sanitize_next_path,
)
from app.core.config import settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models import AuditLog, Role, User


class FakeDB:
    """Stand-in for Session supporting only what the OAuth path uses."""

    def __init__(self, users=(), roles=("USER",)):
        self._users = {user.email: user for user in users}
        self._roles = set(roles)
        self.added: list[object] = []
        self.committed = False

    def scalar(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        value = stmt.whereclause.right.value if stmt.whereclause is not None else None
        if entity is User:
            return self._users.get(value)
        if entity is Role:
            return SimpleNamespace(id=uuid.uuid4(), name=value) if value in self._roles else None
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        return None

    def commit(self):
        self.committed = True


def _fake_user(email="existing@example.com", active=True):
    return SimpleNamespace(
        id=uuid.uuid4(),
        email=email,
        is_active=active,
        last_login_at=None,
        role=SimpleNamespace(name="USER"),
    )


@pytest.fixture()
def oauth_env(monkeypatch):
    monkeypatch.setattr(settings, "oauth_google_client_id", "test-client-id", raising=False)
    monkeypatch.setattr(settings, "oauth_google_client_secret", "test-client-secret", raising=False)
    monkeypatch.setattr(settings, "frontend_url", "http://frontend.test", raising=False)
    monkeypatch.setattr(settings, "backend_url", "http://backend.test", raising=False)


@pytest.fixture()
def client(oauth_env, monkeypatch):
    from app.main import app

    fake_db = FakeDB()
    app.dependency_overrides[get_db] = lambda: fake_db
    with TestClient(app) as test_client:
        yield test_client, fake_db
    app.dependency_overrides.clear()


def _mock_google(monkeypatch, *, verified=True, email="new.user@example.com"):
    monkeypatch.setattr(auth_module, "_exchange_google_code", lambda code: {"access_token": "google-access-token"})
    monkeypatch.setattr(
        auth_module,
        "_fetch_google_identity",
        lambda access_token: GoogleIdentity(subject="sub-123", email=email, full_name="New User", email_verified=verified),
    )


def test_start_builds_authorization_url_with_bound_state_cookie(client):
    http, _ = client
    response = http.get("/api/auth/oauth/google/start", params={"redirect": "/notifications"}, follow_redirects=False)

    assert response.status_code == 303
    location = urlparse(response.headers["location"])
    assert location.scheme == "https"
    assert location.hostname == "accounts.google.com"
    query = parse_qs(location.query)
    assert query["client_id"] == ["test-client-id"]
    # Exact redirect URI contract — must match Google Cloud Console registration.
    assert query["redirect_uri"] == ["http://backend.test/api/auth/oauth/google/callback"]
    assert query["response_type"] == ["code"]
    assert "email" in query["scope"][0] and "profile" in query["scope"][0]

    state = query["state"][0]
    claims = _read_oauth_state(state, "google")
    assert claims["next"] == "/notifications"

    cookie_header = response.headers["set-cookie"]
    assert f"{STATE_COOKIE}=" in cookie_header
    assert "HttpOnly" in cookie_header
    assert cookie_header.split(f"{STATE_COOKIE}=", 1)[1].split(";")[0] == state


def test_start_requires_configuration(oauth_env, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "oauth_google_client_id", "", raising=False)
    http = TestClient(app)
    response = http.get("/api/auth/oauth/google/start", follow_redirects=False)
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_callback_rejects_state_without_matching_cookie(client, monkeypatch):
    http, _ = client
    state = _create_oauth_state("google", "/")
    _mock_google(monkeypatch)
    response = http.get(
        "/api/auth/oauth/google/callback",
        params={"code": "abc", "state": state},
        cookies={STATE_COOKIE: "tampered-value"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "oauth_error=state_mismatch" in response.headers["location"]


def test_callback_rejects_expired_state(client):
    http, _ = client
    now = datetime.now(timezone.utc)
    expired = jwt.encode(
        {"typ": "oauth-state", "provider": "google", "next": "/", "exp": now - timedelta(seconds=1)},
        settings.secret_key,
        algorithm="HS256",
    )
    response = http.get(
        "/api/auth/oauth/google/callback",
        params={"code": "abc", "state": expired},
        cookies={STATE_COOKIE: expired},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "oauth_error=state_mismatch" in response.headers["location"]


def test_state_provider_binding_is_enforced():
    state = _create_oauth_state("google", "/")
    with pytest.raises(JWTError):
        _read_oauth_state(state, "facebook")


def test_sanitize_next_path_blocks_open_redirects():
    assert _sanitize_next_path("/manager") == "/manager"
    assert _sanitize_next_path("https://evil.example") == "/"
    assert _sanitize_next_path("//evil.example") == "/"
    assert _sanitize_next_path(None) == "/"


def test_callback_happy_path_creates_user_and_hands_over_token_pair(client, monkeypatch):
    http, fake_db = client
    _mock_google(monkeypatch)

    start = http.get("/api/auth/oauth/google/start", params={"redirect": "/notifications"}, follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    response = http.get(
        "/api/auth/oauth/google/callback",
        params={"code": "abc", "state": state},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert fake_db.committed is True

    created_users = [obj for obj in fake_db.added if isinstance(obj, User)]
    assert len(created_users) == 1
    new_user = created_users[0]
    assert new_user.email == "new.user@example.com"
    assert new_user.role.name == "USER"
    assert any(isinstance(obj, AuditLog) for obj in fake_db.added)

    location = urlparse(response.headers["location"])
    assert f"{settings.frontend_url}/auth/callback" == f"{location.scheme}://{location.netloc}{location.path}"
    fragment = parse_qs(location.fragment)
    access_claims = decode_token(fragment["access_token"][0])
    refresh_claims = decode_token(fragment["refresh_token"][0], expected_type="refresh")
    assert access_claims["sub"] == str(new_user.id)
    assert refresh_claims["typ"] == "refresh"
    assert fragment["next"] == ["/notifications"]

    # The one-time state cookie must be consumed.
    assert STATE_COOKIE not in response.cookies


def test_callback_links_existing_email_without_duplicates(client, monkeypatch):
    existing = _fake_user("linked@example.com")
    http = client[0]
    fake_db = FakeDB(users=[existing])
    from app.main import app

    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        _mock_google(monkeypatch, email="linked@example.com")
        start = http.get("/api/auth/oauth/google/start", follow_redirects=False)
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        response = http.get(
            "/api/auth/oauth/google/callback",
            params={"code": "abc", "state": state},
            follow_redirects=False,
        )

        assert response.status_code == 303
        fragment = parse_qs(urlparse(response.headers["location"]).fragment)
        assert decode_token(fragment["access_token"][0])["sub"] == str(existing.id)
        # No duplicate user record was created.
        assert not [obj for obj in fake_db.added if isinstance(obj, User)]
        assert fake_db.committed is True
    finally:
        app.dependency_overrides.clear()


def test_callback_rejects_disabled_account(client, monkeypatch):
    disabled = _fake_user("disabled@example.com", active=False)
    http = client[0]
    fake_db = FakeDB(users=[disabled])
    from app.main import app

    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        _mock_google(monkeypatch, email="disabled@example.com")
        start = http.get("/api/auth/oauth/google/start", follow_redirects=False)
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        response = http.get(
            "/api/auth/oauth/google/callback",
            params={"code": "abc", "state": state},
            follow_redirects=False,
        )
        assert "oauth_error=account_disabled" in response.headers["location"]
        assert fake_db.committed is False
    finally:
        app.dependency_overrides.clear()


def test_callback_rejects_unverified_email(client, monkeypatch):
    http, _ = client
    _mock_google(monkeypatch, verified=False)
    start = http.get("/api/auth/oauth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    response = http.get(
        "/api/auth/oauth/google/callback",
        params={"code": "abc", "state": state},
        follow_redirects=False,
    )
    assert "oauth_error=identity_unverified" in response.headers["location"]


def test_callback_surfaces_provider_denials_as_safe_errors(client):
    http, _ = client
    response = http.get(
        "/api/auth/oauth/google/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "oauth_error=user_denied" in response.headers["location"]
    # No token exchange attempted when Google already reported an error.
    assert GOOGLE_TOKEN_URL not in response.headers["location"]


def test_exchange_uses_backend_callback_url_and_secret(oauth_env, monkeypatch):
    captured = {}

    def fake_post(url, data=None, timeout=None):
        captured.update({"url": url, "data": data})
        raise AssertionError("network call intercepted")

    monkeypatch.setattr(auth_module.httpx, "post", fake_post)
    with pytest.raises(AssertionError, match="intercepted"):
        auth_module._exchange_google_code("the-code")
    assert captured["url"] == GOOGLE_TOKEN_URL
    assert captured["data"]["grant_type"] == "authorization_code"
    assert captured["data"]["code"] == "the-code"
    assert captured["data"]["client_id"] == "test-client-id"
    assert captured["data"]["client_secret"] == "test-client-secret"
    assert captured["data"]["redirect_uri"] == "http://backend.test/api/auth/oauth/google/callback"


def test_frontend_error_redirect_targets_login():
    response = _frontend_redirect("state_mismatch")
    assert response.status_code == 303
    assert response.headers["location"].endswith("/login?oauth_error=state_mismatch")
