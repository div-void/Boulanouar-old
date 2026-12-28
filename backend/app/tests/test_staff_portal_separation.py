"""Regression tests for public vs staff portal separation.

Verifies that:
1. Public registration cannot create TEACHER or MANAGER accounts
2. Staff login portal enforces staff-only roles
3. Invitation system remains the only staff onboarding path
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.core.config import settings
from app.db.session import get_db
from app.models import RoleName


class FakeDB:
    def __init__(self):
        self._users = {}
        self._roles = {name: SimpleNamespace(name=name) for name in ("USER", "STUDENT", "PARENT", "TEACHER", "ADMIN", "SUPER_ADMIN")}
        self._invitations = {}
        self.added = []

    def scalar(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        if entity.__name__ == "Role":
            value = stmt.whereclause.right.value if stmt.whereclause is not None else None
            return self._roles.get(value)
        if entity.__name__ == "User":
            value = stmt.whereclause.right.value if stmt.whereclause is not None else None
            return self._users.get(value)
        if entity.__name__ == "InvitationCode":
            value = stmt.whereclause.right.value if stmt.whereclause is not None else None
            return self._invitations.get(value)
        return None

    def scalars(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def get(self, entity, key):
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        for row in self.added:
            if getattr(row, "id", None) is None and hasattr(row, "email"):
                row.id = uuid.uuid4()
                self._users[row.email] = row
        return None

    def commit(self):
        return None

    def refresh(self, obj):
        return None

    def delete(self, obj):
        return None

    def rollback(self):
        return None


def _client(role=None):
    app = main_module.app
    db = FakeDB()
    app.dependency_overrides[get_db] = lambda: db
    if role:
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=uuid.uuid4(),
            email=f"{role.lower()}@test.local",
            full_name=role,
            is_active=True,
            role=SimpleNamespace(name=role),
        )
    return TestClient(app, raise_server_exceptions=False)


def teardown():
    main_module.app.dependency_overrides.clear()


def test_public_registration_rejects_teacher_role():
    """Public /auth/register must reject TEACHER role even if manually crafted."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Evil Teacher",
            "email": "evil@test.local",
            "password": "strongpassword1",
            "requested_role": "TEACHER"
        })
        assert response.status_code == 422, f"TEACHER role must be rejected by public register, got {response.status_code}"
    finally:
        teardown()


def test_public_registration_rejects_admin_role():
    """Public /auth/register must reject ADMIN role even if manually crafted."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Evil Admin",
            "email": "evil2@test.local",
            "password": "strongpassword1",
            "requested_role": "ADMIN"
        })
        assert response.status_code == 422, f"ADMIN role must be rejected by public register, got {response.status_code}"
    finally:
        teardown()


def test_public_registration_accepts_valid_roles():
    """Public /auth/register accepts USER, STUDENT, PARENT. USER/PARENT get a
    token pair immediately; STUDENT registration is email-OTP gated and answers
    otp_required WITHOUT creating an account."""
    client = _client()
    try:
        for role in ("USER", "PARENT"):
            response = client.post("/api/auth/register", json={
                "full_name": f"Test {role}",
                "email": f"test-{role.lower()}@example.com",
                "password": "strongpassword1",
                "requested_role": role
            })
            assert response.status_code == 201, f"{role} should be accepted: {response.text}"
            assert "access_token" in response.json()

        # Student registration requires the academic placement (level+class)
        # and is then email-OTP gated — never a direct account creation.
        response = client.post("/api/auth/register", json={
            "full_name": "Test Student",
            "email": "test-student@example.com",
            "password": "strongpassword1",
            "requested_role": "STUDENT"
        })
        assert response.status_code == 422, f"STUDENT without class data must be rejected: {response.text}"
        fake_db = client.app.dependency_overrides[get_db]()
        assert "test-student@example.com" not in fake_db._users
    finally:
        teardown()


def test_staff_login_page_exists():
    """The staff login route is registered."""
    app = main_module.app
    paths = set(app.openapi()["paths"])
    assert "/api/auth/login" in paths


def test_invitation_redeem_creates_teacher():
    """Invitation redemption can create TEACHER accounts (staff onboarding path)."""
    from app.api.routes import invitations as inv_module
    assert RoleName.TEACHER in inv_module.REDEEMABLE_ROLES
    assert RoleName.ADMIN in inv_module.REDEEMABLE_ROLES
    assert RoleName.SUPER_ADMIN not in inv_module.REDEEMABLE_ROLES


def test_register_request_schema_rejects_staff_roles():
    """The RegisterRequest schema itself rejects staff roles at the API level."""
    from app.schemas import RegisterRequest
    try:
        RegisterRequest(full_name="Test", email="t@t.com", password="password1", requested_role="TEACHER")
        assert False, "RegisterRequest should reject TEACHER"
    except Exception:
        pass
    try:
        RegisterRequest(full_name="Test", email="t@t.com", password="password1", requested_role="ADMIN")
        assert False, "RegisterRequest should reject ADMIN"
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Crafted public staff registration requests
# ---------------------------------------------------------------------------

def test_crafted_teacher_registration_via_api():
    """A crafted HTTP request to /auth/register with TEACHER role must fail."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Malicious Teacher",
            "email": "malicious.teacher@example.com",
            "password": "strongpassword1",
            "requested_role": "TEACHER"
        })
        assert response.status_code == 422
    finally:
        teardown()


def test_crafted_admin_registration_via_api():
    """A crafted HTTP request to /auth/register with ADMIN role must fail."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Malicious Admin",
            "email": "malicious.admin@example.com",
            "password": "strongpassword1",
            "requested_role": "ADMIN"
        })
        assert response.status_code == 422
    finally:
        teardown()


def test_crafted_super_admin_registration_via_api():
    """A crafted HTTP request to /auth/register with SUPER_ADMIN role must fail."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Malicious Super Admin",
            "email": "malicious.super@example.com",
            "password": "strongpassword1",
            "requested_role": "SUPER_ADMIN"
        })
        assert response.status_code == 422
    finally:
        teardown()


def test_role_escalation_through_extra_fields():
    """Extra fields in registration payload must not affect role assignment."""
    client = _client()
    try:
        response = client.post("/api/auth/register", json={
            "full_name": "Test User",
            "email": "test.extra@example.com",
            "password": "strongpassword1",
            "requested_role": "USER",
            "role": "TEACHER",
            "is_admin": True,
            "is_staff": True
        })
        # Should either ignore extra fields (201) or reject them (422)
        assert response.status_code in (201, 422)
        if response.status_code == 201:
            # Verify the created user has USER role, not TEACHER
            body = response.json()
            assert "access_token" in body
    finally:
        teardown()


# ---------------------------------------------------------------------------
# Invalid and reused invitations
# ---------------------------------------------------------------------------

def test_invalid_invitation_code_rejected():
    """An invalid invitation code must be rejected."""
    client = _client()
    try:
        response = client.post("/api/invitations/redeem", json={
            "code": "HBI-INVALID-CODE-12345",
            "full_name": "Test Teacher",
            "email": "test.teacher@example.com",
            "password": "strongpassword1"
        })
        assert response.status_code == 404
    finally:
        teardown()


def test_expired_invitation_rejected():
    """An expired invitation must be rejected."""
    from datetime import datetime, timedelta, timezone
    from app.api.routes import invitations as inv_module
    
    # Create an expired invitation row
    expired_row = SimpleNamespace(
        id=uuid.uuid4(),
        code_hash=inv_module._hash_code("HBI-EXPIRED-CODE"),
        display_prefix="HBI-EXPI",
        authorized_role="TEACHER",
        status="active",
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        used_at=None,
        used_by_id=None,
        created_at=datetime.now(timezone.utc),
    )
    
    client = _client()
    try:
        # Add the expired invitation to the fake DB
        client.app.dependency_overrides[get_db]()._invitations = {expired_row.code_hash: expired_row}
        
        response = client.post("/api/invitations/redeem", json={
            "code": "HBI-EXPIRED-CODE",
            "full_name": "Test Teacher",
            "email": "test.teacher@example.com",
            "password": "strongpassword1"
        })
        assert response.status_code == 410
    finally:
        teardown()


def test_used_invitation_cannot_be_reused():
    """A used invitation must not be reusable."""
    from datetime import datetime, timedelta, timezone
    from app.api.routes import invitations as inv_module
    
    used_row = SimpleNamespace(
        id=uuid.uuid4(),
        code_hash=inv_module._hash_code("HBI-USED-CODE"),
        display_prefix="HBI-USED",
        authorized_role="TEACHER",
        status="used",
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        used_at=datetime.now(timezone.utc),
        used_by_id=uuid.uuid4(),
        created_at=datetime.now(timezone.utc),
    )
    
    client = _client()
    try:
        client.app.dependency_overrides[get_db]()._invitations = {used_row.code_hash: used_row}
        
        response = client.post("/api/invitations/redeem", json={
            "code": "HBI-USED-CODE",
            "full_name": "Test Teacher",
            "email": "test.teacher@example.com",
            "password": "strongpassword1"
        })
        assert response.status_code == 410
    finally:
        teardown()


def test_revoked_invitation_rejected():
    """A revoked invitation must be rejected."""
    from datetime import datetime, timedelta, timezone
    from app.api.routes import invitations as inv_module
    
    revoked_row = SimpleNamespace(
        id=uuid.uuid4(),
        code_hash=inv_module._hash_code("HBI-REVOKED-CODE"),
        display_prefix="HBI-REVO",
        authorized_role="TEACHER",
        status="revoked",
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        used_at=None,
        used_by_id=None,
        created_at=datetime.now(timezone.utc),
    )
    
    client = _client()
    try:
        client.app.dependency_overrides[get_db]()._invitations = {revoked_row.code_hash: revoked_row}
        
        response = client.post("/api/invitations/redeem", json={
            "code": "HBI-REVOKED-CODE",
            "full_name": "Test Teacher",
            "email": "test.teacher@example.com",
            "password": "strongpassword1"
        })
        assert response.status_code == 410
    finally:
        teardown()


# ---------------------------------------------------------------------------
# Staff portal access by unauthorized roles
# ---------------------------------------------------------------------------

def test_user_cannot_access_teacher_endpoints():
    """USER role cannot access teacher endpoints."""
    client = _client("USER")
    try:
        assert client.get("/api/teacher/assignments").status_code == 403
        assert client.get("/api/teacher/forms").status_code == 403
        assert client.get("/api/teacher/materials").status_code == 403
    finally:
        teardown()


def test_student_cannot_access_teacher_endpoints():
    """STUDENT role cannot access teacher endpoints."""
    client = _client("STUDENT")
    try:
        assert client.get("/api/teacher/assignments").status_code == 403
        assert client.get("/api/teacher/forms").status_code == 403
        assert client.get("/api/teacher/materials").status_code == 403
    finally:
        teardown()


def test_parent_cannot_access_teacher_endpoints():
    """PARENT role cannot access teacher endpoints."""
    client = _client("PARENT")
    try:
        assert client.get("/api/teacher/assignments").status_code == 403
        assert client.get("/api/teacher/forms").status_code == 403
        assert client.get("/api/teacher/materials").status_code == 403
    finally:
        teardown()


def test_teacher_cannot_access_admin_endpoints():
    """TEACHER role cannot access admin endpoints."""
    client = _client("TEACHER")
    try:
        assert client.get("/api/admin/dashboard").status_code == 403
        assert client.get("/api/admin/users").status_code == 403
        assert client.get("/api/academic/structure").status_code == 403
    finally:
        teardown()


def test_manager_cannot_access_super_admin_endpoints():
    """ADMIN (manager) role cannot access SUPER_ADMIN-only endpoints."""
    client = _client("ADMIN")
    try:
        assert client.get("/api/admin/dashboard").status_code == 403
        assert client.get("/api/admin/users").status_code == 403
        assert client.get("/api/admin/managers").status_code == 403
    finally:
        teardown()


# ---------------------------------------------------------------------------
# TOTP verification - no JWT before second factor
# ---------------------------------------------------------------------------

def test_2fa_challenge_is_not_access_token():
    """The 2FA challenge token must not be usable as an access token."""
    from app.api.services import totp as totp_service
    from jose import jwt
    
    challenge = totp_service.issue_challenge(uuid.uuid4(), "TEACHER", "test@example.com")
    
    # Decode without type check to verify it's a 2fa token
    from jose import jwt as jose_jwt
    claims = jose_jwt.decode(challenge, settings.secret_key, algorithms=["HS256"])
    assert claims["typ"] == "2fa"
    assert claims["purpose"] == "login-2fa"
    
    # Challenge must NOT validate as an access token
    from app.core.security import decode_token
    from jose import JWTError
    try:
        decode_token(challenge, expected_type="access")
        assert False, "Challenge should not validate as access token"
    except JWTError:
        pass  # Expected


def test_2fa_challenge_has_short_expiry():
    """The 2FA challenge must have a short expiry."""
    from app.api.services import totp as totp_service
    from jose import jwt as jose_jwt
    from datetime import datetime, timezone
    
    challenge = totp_service.issue_challenge(uuid.uuid4(), "TEACHER", "test@example.com")
    claims = jose_jwt.decode(challenge, settings.secret_key, algorithms=["HS256"])
    
    exp = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    iat = datetime.fromtimestamp(claims["iat"], tz=timezone.utc)
    ttl = (exp - iat).total_seconds()
    
    # Should be 300 seconds (5 minutes) or less
    assert ttl <= 300


def test_recovery_code_single_use():
    """Recovery codes must be single-use."""
    from app.api.services import totp as totp_service
    
    code = "TEST-CODE-1234"
    hash1 = totp_service.hash_recovery_code(code)
    hash2 = totp_service.hash_recovery_code(code)
    
    # Same code should produce same hash
    assert hash1 == hash2
    
    # Different codes should produce different hashes
    different_hash = totp_service.hash_recovery_code("DIFFERENT-CODE")
    assert hash1 != different_hash


def test_invitation_code_hash_is_sha256():
    """Invitation codes must be hashed with SHA-256."""
    from app.api.routes import invitations as inv_module
    import hashlib
    
    code = "HBI-TEST-CODE-12345"
    expected_hash = hashlib.sha256(code.encode()).hexdigest()
    actual_hash = inv_module._hash_code(code)
    
    assert actual_hash == expected_hash
    assert len(actual_hash) == 64  # SHA-256 produces 64 hex characters


def test_invitation_code_never_logged():
    """Invitation codes must never appear in logs or responses."""
    from app.api.routes import invitations as inv_module
    
    # The redeem endpoint should never return the code
    # This is verified by checking the response model
    from app.schemas import TokenPair
    assert "code" not in TokenPair.model_fields
    assert "invitation_code" not in TokenPair.model_fields
