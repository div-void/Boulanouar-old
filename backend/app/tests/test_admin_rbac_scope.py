"""Regression tests for the ADMIN (institution director) vs SUPER_ADMIN
(general admin) privilege boundary.

Contract under test (documented in README):
  - SUPER_ADMIN = General Admin — entire platform (users, managers,
    institutions, audit, platform dashboard).
  - ADMIN = Institution Director / Manager — own institution only.

The backend ADMIN role maps to the frontend "MANAGER". It must be able to
manage its own institution (/api/manager/* and registration requests) but
must NOT reach the platform-wide administrative surface (/api/admin/*
where it lists every user, every director, every institution, the audit
trail or the cross-institution dashboard).

These are HTTP-level tests: they exercise the real routed endpoints and
the require_roles dependency chain, not just the frontend.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.db.session import get_db


class FakeDB:
    """Minimal in-memory session stub. For denied roles the endpoint fails at
    the require_roles gate before touching the DB, so no real queries run.
    For allowed hops (SUPER_ADMIN) the list endpoints only call
    scalar/scalars/execute which we stub to empty results."""

    def scalar(self, stmt):
        return None

    def scalars(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def execute(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None, scalar_one_or_none=lambda: None)

    def get(self, entity, key):
        return None

    def add(self, obj):
        return None

    def flush(self):
        return None

    def commit(self):
        return None

    def refresh(self, obj):
        return None

    def rollback(self):
        return None


def _user(role: str, uid: str = "00000000-0000-0000-0000-0000000000ff") -> SimpleNamespace:
    return SimpleNamespace(
        id=uid,
        email=f"{role.lower()}@example.com",
        full_name=role.capitalize(),
        is_active=True,
        role=SimpleNamespace(name=role),
    )


def _client(role: str | None) -> TestClient:
    app = main_module.app
    db = FakeDB()
    app.dependency_overrides[get_db] = lambda: db
    if role is not None:
        app.dependency_overrides[current_user] = lambda: _user(role)
    return TestClient(app, raise_server_exceptions=False)


def teardown() -> None:
    main_module.app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Platform-wide /admin/* endpoints belong to SUPER_ADMIN only.
# ---------------------------------------------------------------------------

PLATFORM_ENDPOINTS = [
    "/api/admin/dashboard",
    "/api/admin/institutions",
    "/api/admin/users",
    "/api/admin/managers",
    "/api/admin/audit",
]


@pytest.mark.parametrize("endpoint", PLATFORM_ENDPOINTS)
def test_super_admin_can_access_platform_endpoints(endpoint):
    client = _client("SUPER_ADMIN")
    try:
        response = client.get(endpoint)
        # Reached the handler (passed the gate) — a 200/empty list is fine.
        assert response.status_code == 200, f"{endpoint} -> {response.status_code}: {response.text}"
    finally:
        teardown()


@pytest.mark.parametrize("endpoint", PLATFORM_ENDPOINTS)
def test_admin_denied_platform_endpoints(endpoint):
    client = _client("ADMIN")
    try:
        response = client.get(endpoint)
        assert response.status_code == 403, (
            f"ADMIN must be forbidden from {endpoint} (got {response.status_code}: {response.text})"
        )
    finally:
        teardown()


@pytest.mark.parametrize("role", ["TEACHER", "STUDENT", "PARENT", "USER"])
@pytest.mark.parametrize("endpoint", PLATFORM_ENDPOINTS)
def test_non_admin_roles_denied_platform_endpoints(role, endpoint):
    client = _client(role)
    try:
        response = client.get(endpoint)
        assert response.status_code == 403, (
            f"{role} must be forbidden from {endpoint} (got {response.status_code})"
        )
    finally:
        teardown()


@pytest.mark.parametrize("endpoint", PLATFORM_ENDPOINTS)
def test_anonymous_denied_platform_endpoints(endpoint):
    client = _client(None)  # no current_user override -> 401 from oauth2_scheme
    try:
        response = client.get(endpoint)
        assert response.status_code == 401, f"anonymous {endpoint} -> {response.status_code}"
    finally:
        teardown()


# ---------------------------------------------------------------------------
# Institution management stays available to ADMIN: registration requests.
# The manager frontend reviews registration requests via these endpoints.
# ---------------------------------------------------------------------------


def test_admin_can_list_registration_requests():
    client = _client("ADMIN")
    try:
        response = client.get("/api/admin/registration-requests")
        assert response.status_code == 200, response.text
    finally:
        teardown()


def test_super_admin_can_list_registration_requests():
    client = _client("SUPER_ADMIN")
    try:
        response = client.get("/api/admin/registration-requests")
        assert response.status_code == 200, response.text
    finally:
        teardown()


def test_manager_role_uses_admin_registration_requests():
    # The backend has no separate MANAGER role: institution director == ADMIN.
    # The frontend "MANAGER" maps to backend ADMIN, which must keep this feed.
    client = _client("ADMIN")
    try:
        response = client.get("/api/admin/registration-requests")
        assert response.status_code == 200, response.text
    finally:
        teardown()


# ---------------------------------------------------------------------------
# User management (/api/users/* and /api/{id}) is SUPER_ADMIN only.
# ---------------------------------------------------------------------------


def test_super_admin_can_list_users():
    client = _client("SUPER_ADMIN")
    try:
        response = client.get("/api/users")
        assert response.status_code == 200, response.text
    finally:
        teardown()


def test_admin_denied_list_users():
    client = _client("ADMIN")
    try:
        response = client.get("/api/users")
        assert response.status_code == 403, f"ADMIN denied /api/users (got {response.status_code})"
    finally:
        teardown()


def test_student_denied_list_users():
    client = _client("STUDENT")
    try:
        response = client.get("/api/users")
        assert response.status_code == 403, f"STUDENT denied /api/users (got {response.status_code})"
    finally:
        teardown()


def test_anonymous_denied_list_users():
    client = _client(None)
    try:
        response = client.get("/api/users")
        assert response.status_code == 401
    finally:
        teardown()
