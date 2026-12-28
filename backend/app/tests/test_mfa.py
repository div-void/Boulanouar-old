"""TOTP two-factor authentication regression tests.

Runs against the real routed endpoints (TestClient) with an in-memory SQLite
database, exercising the full login -> challenge -> verify flow and the 2FA
management endpoints end-to-end.
"""

from __future__ import annotations

import os

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.api.deps import current_user
from app.core.security import encrypt_secret, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.models import Role, User, UserBackupCode

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://p:p@db.invalid:5432/x")

PASSWORD = "StrongPass123!"


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def client(db):
    app = main_module.app
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def _create_user(db, email="user@example.com", password=PASSWORD, role_name="USER") -> User:
    role = db.execute(select(Role).where(Role.name == role_name)).scalar_one_or_none()
    if not role:
        role = Role(name=role_name)
        db.add(role)
        db.flush()
    user = User(email=email, full_name="Test User", password_hash=hash_password(password), role=role, is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _as_user(user):
    main_module.app.dependency_overrides[current_user] = lambda: user


def _unset_user():
    main_module.app.dependency_overrides.pop(current_user, None)


def _enable_2fa_direct(db, user, secret: str, codes_count: int = 8) -> list[str]:
    """Set up 2FA with a KNOWN secret we control (skips the setup UI flow) so
    login verification can be asserted deterministically."""
    user.totp_enabled = True
    user.totp_secret_ciphertext = encrypt_secret(secret)
    user.totp_enabled_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    db.add(user)
    codes = [f"ABC1-DEF2-{i:04d}" for i in range(codes_count)]
    for code in codes:
        from app.api.services import totp as totp_service

        db.add(UserBackupCode(user_id=user.id, code_hash=totp_service.hash_recovery_code(code)))
    db.commit()
    return codes


def _challenge(client, email="user@example.com") -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["requires_2fa"] is True, body
    return body["challenge"]


def _code(secret: str) -> str:
    return pyotp.TOTP(secret).now()


# ---------------------------------------------------------------------------
# 1. Without 2FA the login flow is unchanged.
# ---------------------------------------------------------------------------


def test_user_without_2fa_logs_in_normally(client, db):
    _create_user(db)
    resp = client.post("/api/auth/login", json={"email": "user@example.com", "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body and "refresh_token" in body
    assert body.get("requires_2fa") is not True


# ---------------------------------------------------------------------------
# 2-3. With 2FA: challenge issued, no tokens before second factor.
# ---------------------------------------------------------------------------


def test_2fa_user_gets_challenge_and_no_jwt_before_verification(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    resp = client.post("/api/auth/login", json={"email": "user@example.com", "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["requires_2fa"] is True
    assert "challenge" in body
    assert "access_token" not in body
    assert "refresh_token" not in body


# ---------------------------------------------------------------------------
# 4-6. Setup enable semantics.
# ---------------------------------------------------------------------------


def test_setup_returns_secret_and_uri_without_enabling(client, db):
    user = _create_user(db)
    _as_user(user)
    try:
        resp = client.post("/api/auth/2fa/setup")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["provisioning_uri"].startswith("otpauth://totp/")
        assert "secret" in data
        db.refresh(user)
        assert user.totp_enabled is False  # calling setup must NOT enable
    finally:
        _unset_user()


def test_incorrect_code_does_not_enable_setup(client, db):
    user = _create_user(db)
    _as_user(user)
    try:
        setup = client.post("/api/auth/2fa/setup").json()
        secret = setup["secret"]
        bad = "000000" if _code(secret) != "000000" else "111111"
        verify = client.post("/api/auth/2fa/setup/verify", json={"code": bad})
        assert verify.status_code == 400
        db.refresh(user)
        assert user.totp_enabled is False
    finally:
        _unset_user()


def test_correct_code_enables_setup_and_returns_codes(client, db):
    user = _create_user(db)
    _as_user(user)
    try:
        setup = client.post("/api/auth/2fa/setup").json()
        secret = setup["secret"]
        verify = client.post("/api/auth/2fa/setup/verify", json={"code": _code(secret)})
        assert verify.status_code == 200, verify.text
        codes = verify.json()["codes"]
        assert len(codes) >= 8
        db.refresh(user)
        assert user.totp_enabled is True
        # Ciphertext is not the plaintext secret.
        assert secret not in (user.totp_secret_ciphertext or "")
    finally:
        _unset_user()


def test_setup_verify_requires_pending_secret(client, db):
    user = _create_user(db)
    _as_user(user)
    try:
        resp = client.post("/api/auth/2fa/setup/verify", json={"code": "123456"})
        assert resp.status_code == 400
    finally:
        _unset_user()


# ---------------------------------------------------------------------------
# 7-10. Login completion with TOTP.
# ---------------------------------------------------------------------------


def test_correct_totp_completes_login(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    challenge = _challenge(client)
    resp = client.post("/api/auth/2fa/verify", json={"challenge": challenge, "code": _code(secret)})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body and "refresh_token" in body


def test_incorrect_totp_fails_login(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    challenge = _challenge(client)
    bad = "000000" if _code(secret) != "000000" else "111111"
    resp = client.post("/api/auth/2fa/verify", json={"challenge": challenge, "code": bad})
    assert resp.status_code == 401


def test_invalid_challenge_fails(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    resp = client.post("/api/auth/2fa/verify", json={"challenge": "garbage.token.value", "code": "123456"})
    assert resp.status_code == 401


def test_consumed_challenge_cannot_be_reused(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    codes = _enable_2fa_direct(db, user, secret)
    challenge = _challenge(client)
    # Complete once with a recovery code.
    assert client.post("/api/auth/2fa/recovery", json={"challenge": challenge, "recovery_code": codes[0]}).status_code == 200
    # Reusing the same challenge must fail.
    resp = client.post("/api/auth/2fa/verify", json={"challenge": challenge, "code": _code(secret)})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 11-14. Recovery codes.
# ---------------------------------------------------------------------------


def test_recovery_code_completes_login(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    codes = _enable_2fa_direct(db, user, secret)
    challenge = _challenge(client)
    resp = client.post("/api/auth/2fa/recovery", json={"challenge": challenge, "recovery_code": codes[0]})
    assert resp.status_code == 200, resp.text
    assert "access_token" in resp.json()


def test_recovery_code_is_single_use(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    codes = _enable_2fa_direct(db, user, secret)
    c1 = _challenge(client)
    assert client.post("/api/auth/2fa/recovery", json={"challenge": c1, "recovery_code": codes[0]}).status_code == 200
    c2 = _challenge(client)
    resp = client.post("/api/auth/2fa/recovery", json={"challenge": c2, "recovery_code": codes[0]})
    assert resp.status_code == 401  # consumed code


def test_invalid_recovery_code_fails(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    challenge = _challenge(client)
    resp = client.post("/api/auth/2fa/recovery", json={"challenge": challenge, "recovery_code": "NOPE-NOPE-0000"})
    assert resp.status_code == 401


def test_regenerate_invalidates_old_codes(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    old_codes = _enable_2fa_direct(db, user, secret)
    _as_user(user)
    try:
        resp = client.post("/api/auth/2fa/recovery-codes", json={"password": PASSWORD, "code": _code(secret)})
        assert resp.status_code == 200, resp.text
        new_codes = resp.json()["codes"]
        assert len(new_codes) >= 8
    finally:
        _unset_user()
    # Old codes are invalidated.
    challenge = _challenge(client)
    resp = client.post("/api/auth/2fa/recovery", json={"challenge": challenge, "recovery_code": old_codes[0]})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 15. Disable requires strong re-authentication.
# ---------------------------------------------------------------------------


def test_disable_requires_password_and_totp(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    _as_user(user)
    try:
        # Wrong password -> 403.
        assert client.post("/api/auth/2fa/disable", json={"password": "wrongpass", "code": _code(secret)}).status_code == 403
        db.refresh(user)
        assert user.totp_enabled is True
        # Correct password + wrong code -> 403.
        bad = "000000" if _code(secret) != "000000" else "111111"
        assert client.post("/api/auth/2fa/disable", json={"password": PASSWORD, "code": bad}).status_code == 403
        # Correct both -> success and 2FA removed.
        resp = client.post("/api/auth/2fa/disable", json={"password": PASSWORD, "code": _code(secret)})
        assert resp.status_code == 200, resp.text
        db.refresh(user)
        assert user.totp_enabled is False
        assert not user.totp_secret_ciphertext
    finally:
        _unset_user()


# ---------------------------------------------------------------------------
# 16. IDOR: endpoints target the authenticated user, not a supplied id.
# ---------------------------------------------------------------------------


def test_status_reflects_authenticated_user_only(client, db):
    u1 = _create_user(db, email="a@example.com")
    _create_user(db, email="b@example.com")
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, u1, secret)
    _as_user(u1)
    try:
        resp = client.get("/api/auth/2fa/status")
        assert resp.json()["enabled"] is True
        # There is no way to query another user's status (no id parameter).
    finally:
        _unset_user()


# ---------------------------------------------------------------------------
# 18-19. Secret / codes never leaked after setup.
# ---------------------------------------------------------------------------


def test_active_secret_not_returned_in_status(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret)
    _as_user(user)
    try:
        resp = client.get("/api/auth/2fa/status")
        body = resp.json()
        assert "secret" not in body
        assert "password" not in str(body).lower()
    finally:
        _unset_user()


def test_backup_codes_not_returned_after_regeneration_window(client, db):
    user = _create_user(db)
    secret = pyotp.random_base32()
    _enable_2fa_direct(db, user, secret, codes_count=8)
    # status endpoint must not expose codes
    _as_user(user)
    try:
        resp = client.get("/api/auth/2fa/status")
        assert "codes" not in resp.json()
    finally:
        _unset_user()


# ---------------------------------------------------------------------------
# 2. non-2FA login path remains intact across roles.
# ---------------------------------------------------------------------------


def test_public_login_roles_without_2fa(client, db):
    """Ordinary roles sign in through the public endpoint."""
    for role in ("STUDENT", "PARENT", "USER"):
        email = f"{role.lower()}@example.com"
        _create_user(db, email=email, role_name=role)
        resp = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert resp.status_code == 200, f"{role}: {resp.text}"
        assert "access_token" in resp.json()


def test_public_login_rejects_staff_roles(client, db):
    """Staff roles must NOT be able to sign in through the public endpoint."""
    for role in ("ADMIN", "TEACHER", "SUPER_ADMIN"):
        email = f"{role.lower()}@example.com"
        _create_user(db, email=email, role_name=role)
        resp = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert resp.status_code == 403, f"{role} must be rejected by public login: {resp.text}"
        assert "access_token" not in resp.json()


def test_staff_login_accepts_staff_roles(client, db):
    """Staff roles sign in through the dedicated staff endpoint."""
    for role in ("ADMIN", "TEACHER", "SUPER_ADMIN"):
        email = f"{role.lower()}@example.com"
        _create_user(db, email=email, role_name=role)
        resp = client.post("/api/auth/staff/login", json={"email": email, "password": PASSWORD})
        assert resp.status_code == 200, f"{role}: {resp.text}"
        assert "access_token" in resp.json()


def test_staff_login_rejects_ordinary_roles(client, db):
    """Ordinary roles cannot use the staff login endpoint."""
    for role in ("STUDENT", "PARENT", "USER"):
        email = f"{role.lower()}@example.com"
        _create_user(db, email=email, role_name=role)
        resp = client.post("/api/auth/staff/login", json={"email": email, "password": PASSWORD})
        assert resp.status_code == 403, f"{role} must be rejected by staff login: {resp.text}"
        assert "access_token" not in resp.json()
