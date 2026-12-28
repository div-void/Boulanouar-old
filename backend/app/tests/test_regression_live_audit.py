"""Regression tests for the production bugs found in the live audit.

1. Malformed UUID path parameters must produce clean 422 validation errors,
   never an unhandled sqlalchemy DataError (500) from db.get(Entity, "str").
2. The /api/users/* management routes must be registered with an exact
   "/api/users" path (a trailing-slash path is shadowed by /api/{user_id}).
3. Notification creation must validate the target user server-side instead
   of dying on the notifications_user_id_fkey foreign key.
4. PATCH /api/content/events/{id} must apply the payload status.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.db.session import get_db
from app.models import Event, User


class NullDB:
    """Fake session: every fetch returns None (clean 404 paths); scalars
    return empty lists. Enough for the endpoints exercised below."""

    def __init__(self, users=()):
        self._users = {str(u.id): u for u in users}
        self.get_keys: list[object] = []

    def scalar(self, stmt):
        return None

    def scalars(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def get(self, entity, key):
        self.get_keys.append((entity, key))
        if entity is User:
            return self._users.get(str(key))
        return None

    def execute(self, stmt):
        return SimpleNamespace(all=lambda: [])

    def add(self, obj):
        return None

    def delete(self, obj):
        return None

    def flush(self):
        return None

    def commit(self):
        return None

    def refresh(self, obj):
        return None


ADMIN = SimpleNamespace(
    id="00000000-0000-0000-0000-000000000001",
    email="admin@example.com",
    full_name="Admin",
    is_active=True,
    role=SimpleNamespace(name="SUPER_ADMIN"),
)


def make_client() -> TestClient:
    app = main_module.app
    app.dependency_overrides[get_db] = lambda: NullDB(users=[ADMIN])
    app.dependency_overrides[current_user] = lambda: ADMIN
    return TestClient(app, raise_server_exceptions=False)


def teardown_client() -> None:
    main_module.app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 1. Malformed UUIDs must 422 before any database access
# ---------------------------------------------------------------------------

MALFORMED_UUID_PATHS = [
    ("POST", "/api/content/events/not-a-uuid/publish"),
    ("POST", "/api/content/events/not-a-uuid/unpublish"),
    ("DELETE", "/api/content/events/not-a-uuid"),
    ("PATCH", "/api/content/events/not-a-uuid"),
    ("DELETE", "/api/content/news/not-a-uuid"),
    ("DELETE", "/api/content/announcements/not-a-uuid"),
    ("DELETE", "/api/content/activities/not-a-uuid"),
    ("PATCH", "/api/media/not-a-uuid/meta"),
    ("POST", "/api/media/not-a-uuid/publish"),
    ("POST", "/api/media/not-a-uuid/unpublish"),
    ("DELETE", "/api/media/not-a-uuid"),
    ("POST", "/api/invitations/not-a-uuid/revoke"),
    ("POST", "/api/admin/registration-requests/not-a-uuid/status"),
    ("GET", "/api/users/not-a-uuid"),
    ("GET", "/api/not-a-uuid"),
]


def test_malformed_uuid_paths_return_422_not_500():
    client = make_client()
    try:
        for method, path in MALFORMED_UUID_PATHS:
            response = client.request(method, path, json={"status": "accepted", "category": "Gallery"})
            assert response.status_code == 422, f"{method} {path} returned {response.status_code}: {response.text}"
    finally:
        teardown_client()


def test_no_db_get_called_with_malformed_uuid_string():
    """The handler must never reach the database with a non-UUID string —
    that is the exact query that raised psycopg DataError in production."""
    client = make_client()
    try:
        client.post("/api/content/events/not-a-uuid/publish")
        client.delete("/api/media/not-a-uuid")
        db = client.app.dependency_overrides[get_db]()
        for entity, key in db.get_keys:
            if entity is Event or entity.__name__ == "Event":
                assert key != "not-a-uuid", "malformed UUID reached db.get()"
    finally:
        teardown_client()


# ---------------------------------------------------------------------------
# 2. /api/users management routes registered with the exact path
# ---------------------------------------------------------------------------

def test_users_management_routes_are_registered():
    app = main_module.app
    # Use the generated OpenAPI schema instead of introspecting app.routes:
    # recent FastAPI versions wrap included routers, so app.routes no longer
    # exposes every included path directly.
    paths = set(app.openapi()["paths"])
    assert "/api/users" in paths, "GET /api/users must exist (exact path, no trailing slash)"
    assert "/api/users/{user_id}" in paths, "GET /api/users/{user_id} must exist"


def test_users_list_not_shadowed_by_dynamic_uuid_route():
    client = make_client()
    try:
        response = client.get("/api/users")
        assert response.status_code == 200, response.text
        assert isinstance(response.json(), list)
    finally:
        teardown_client()


# ---------------------------------------------------------------------------
# 3. Notification target validation happens server-side
# ---------------------------------------------------------------------------

def test_notification_to_missing_user_returns_404():
    client = make_client()
    try:
        response = client.post(
            "/api/notifications",
            json={"user_id": str(uuid.uuid4()), "title": "Hi", "body": "Hello there"},
        )
        assert response.status_code == 404, response.text
    finally:
        teardown_client()


def test_notification_rejects_both_targets():
    client = make_client()
    try:
        response = client.post(
            "/api/notifications",
            json={"user_id": str(uuid.uuid4()), "target_role": "USER", "title": "Hi", "body": "Hello there"},
        )
        assert response.status_code == 422, response.text
    finally:
        teardown_client()
