"""Route registration and shadowing regression tests.

The users router owns the root-level dynamic path /api/{user_id}. It must be
registered LAST so it can never shadow the single-segment static routes of
other routers (/api/notifications, /api/invitations, ...). These tests pin
that contract: a request for a static route must reach the static route,
never fall into the UUID path parameter of the users router.
"""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.db.session import get_db
from app.models import User


class RouteDB:
    """Minimal fake session: enough for the endpoints these tests hit."""

    def __init__(self, users=()):
        self._users = {str(u.id): u for u in users}
        self.scalar_calls: list[tuple[str, object]] = []

    def scalar(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        self.scalar_calls.append(("scalar", entity))
        return None

    def scalars(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        self.scalar_calls.append(("scalars", entity))
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def get(self, entity, key):
        # Record every entity fetched by primary key — the users router would
        # call this with entity=User and a non-UUID string if shadowing regressed.
        self.scalar_calls.append(("get", (entity, key)))
        if entity is User:
            return self._users.get(str(key))
        return None

    def execute(self, stmt):
        return SimpleNamespace(all=lambda: [])

    def add(self, obj):
        return None

    def commit(self):
        return None

    def refresh(self, obj):
        return None


ADMIN_ID = "00000000-0000-0000-0000-000000000001"
ADMIN = SimpleNamespace(
    id=ADMIN_ID,
    email="admin@example.com",
    full_name="Admin",
    is_active=True,
    role=SimpleNamespace(name="SUPER_ADMIN"),
)


def make_client() -> TestClient:
    app = main_module.app
    db = RouteDB(users=[ADMIN])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: ADMIN
    return TestClient(app, raise_server_exceptions=False)


def teardown_client() -> None:
    main_module.app.dependency_overrides.clear()


def test_root_level_static_routes_are_not_shadowed():
    """GET /api/notifications and /api/invitations must reach their own
    handlers, not the users router's /api/{user_id} lookup."""
    client = make_client()
    try:
        for path in ("/api/notifications", "/api/invitations", "/api/notifications/unread-count"):
            response = client.get(path)
            assert response.status_code == 200, f"{path} returned {response.status_code}: {response.text}"
    finally:
        teardown_client()


def test_users_dynamic_route_accepts_valid_uuid():
    client = make_client()
    try:
        response = client.get(f"/api/{ADMIN_ID}")
        assert response.status_code == 200, response.text
        assert response.json()["email"] == "admin@example.com"
    finally:
        teardown_client()


def test_users_dynamic_route_rejects_non_uuid_with_422():
    """A non-UUID path segment must produce a clean 422 (FastAPI validation),
    never a database lookup with an arbitrary string."""
    client = make_client()
    try:
        response = client.get("/api/definitely-not-a-uuid")
        assert response.status_code == 422, response.text
    finally:
        teardown_client()


def test_no_user_lookup_for_static_routes():
    """The users router must not be consulted for /api/notifications at all —
    if shadowing regressed, a User entity would be fetched with the string
    'notifications' as its key."""
    client = make_client()
    try:
        client.get("/api/notifications")
        client.get("/api/invitations")
        gets = [call for call in client.app.dependency_overrides[get_db]().scalar_calls if call[0] == "get"]
        for _, payload in gets:
            entity, key = payload
            assert not (entity is User and key in ("notifications", "invitations")), (
                f"Route shadowing regressed: users router fetched User with key {key!r}"
            )
    finally:
        teardown_client()
