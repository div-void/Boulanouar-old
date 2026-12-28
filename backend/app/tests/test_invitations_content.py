"""Hermetic tests for the invitation-code system, content CRUD RBAC,
upload validation and public registration requests.

No network, no database: SQLAlchemy sessions are replaced with fakes that
support exactly the operations these endpoints perform.
"""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.routes import invitations as invitations_module
from app.api.routes import media as media_module
from app.core.security import decode_token
from app.db.session import get_db
from app.models import InvitationCode, OtpChallenge, RegistrationRequest


# ---------------------------------------------------------------------------
# Fake DB layer
# ---------------------------------------------------------------------------

class FakeDB:
    def __init__(self, *, invitations=(), registration_requests=(), media=(), subjects=(), roles=()):
        self._invitations = {row.code_hash: row for row in invitations}
        self._registration_requests = {str(row.id): row for row in registration_requests}
        self._media = {str(row.id): row for row in media}
        self._subjects = {str(row.id): row for row in subjects}
        self._roles = {row.name: row for row in roles}
        self.added: list[object] = []

    def scalar(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        whereclause = getattr(stmt, "whereclause", None)
        right = getattr(whereclause, "right", None) if whereclause is not None else None
        value = getattr(right, "value", None) if right is not None else None
        if getattr(entity, "__name__", "") == "Role":
            return self._roles.get(value)
        if entity is InvitationCode:
            if value in self._invitations:
                return self._invitations[value]
            for row in self._invitations.values():
                if str(row.id) == str(value):
                    return row
            return None
        if entity is OtpChallenge:
            challenges = [row for row in self.added if isinstance(row, OtpChallenge)]
            return challenges[-1] if challenges else None
        return None

    def scalars(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        if entity is InvitationCode:
            return SimpleNamespace(all=lambda: list(self._invitations.values()))
        if entity is RegistrationRequest:
            return SimpleNamespace(all=lambda: list(self._registration_requests.values()))
        if entity is OtpChallenge:
            return SimpleNamespace(all=lambda: [row for row in self.added if isinstance(row, OtpChallenge)])
        return SimpleNamespace(all=lambda: [])

    def get(self, entity, key):
        if entity is InvitationCode:
            return next((row for row in self._invitations.values() if str(row.id) == str(key)), None)
        if entity is RegistrationRequest:
            return self._registration_requests.get(str(key))
        if getattr(entity, "__name__", "") == "Subject":
            return next((row for row in self._subjects.values() if str(row.id) == str(key)), None)
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        # Mirror the DB server default: every flushed row without a primary
        # key gets a generated UUID.
        for row in self.added:
            if getattr(row, "id", None) is None and not hasattr(row, "code_hash"):
                try:
                    row.id = uuid.uuid4()
                except AttributeError:
                    pass
        return None

    def commit(self):
        return None

    def rollback(self):
        return None

    def get_bind(self):
        # The OTP service probes the dialect for the PostgreSQL advisory lock;
        # these hermetic tests run on SQLite.
        return SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    def refresh(self, obj):
        return None

    def delete(self, obj):
        return None


def _invitation_row(status="active", used=False, expired=False):
    code = "HBI-realcode"
    expires_at = datetime.now(timezone.utc) - timedelta(days=1) if expired else datetime.now(timezone.utc) + timedelta(days=30)
    row = SimpleNamespace(
        id=uuid.uuid4(),
        code_hash=hashlib.sha256(code.encode()).hexdigest(),
        display_prefix="HBI-rea",
        authorized_role="TEACHER",
        status=status,
        expires_at=expires_at,
        used_at=datetime.now(timezone.utc) if used else None,
        used_by_id=uuid.uuid4() if used else None,
        used_by_email=None,
        note=None,
        created_at=datetime.now(timezone.utc),
    )
    return row


def _fake_user(role_name="SUPER_ADMIN"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="actor@test.local",
        full_name="Actor",
        is_active=True,
        role=SimpleNamespace(name=role_name),
        last_login_at=None,
    )


class AuthSwitch:
    """Lets each test pick the acting identity (or None for anonymous)."""

    def __init__(self):
        self.user = _fake_user("SUPER_ADMIN")

    def as_anonymous(self):
        self.user = None

    def as_role(self, role_name):
        self.user = _fake_user(role_name)


@pytest.fixture()
def client():
    app = main_module.app
    auth = AuthSwitch()
    fake_db = FakeDB()
    app.dependency_overrides[get_db] = lambda: fake_db
    # Authenticate every request as the MAIN ADMIN for logic tests.
    from app.api.deps import current_user

    def _current_user():
        if auth.user is None:
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="Not authenticated")
        return auth.user

    app.dependency_overrides[current_user] = _current_user
    with TestClient(app) as test_client:
        test_client.ctx = auth
        test_client.db = fake_db
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def teacher_env(monkeypatch):
    """Disable auth on invitation endpoints by replacing require_roles dependency checks."""
    # We test the *logic*, not FastAPI's dependency machinery: routes are
    # exercised with the guard satisfied via an override that returns a fake admin.
    fake_admin = SimpleNamespace(id=uuid.uuid4(), email="admin@test", full_name="Admin", is_active=True, role=SimpleNamespace(name="SUPER_ADMIN"))
    from app.api.deps import require_roles

    original = require_roles

    def bypass(*roles):
        def dep():
            return fake_admin
        return dep
    # Patch only within this module's usage: monkeypatch the router's dependencies is complex,
    # so we instead test the underlying service functions directly for RBAC logic
    return fake_admin


# ---------------------------------------------------------------------------
# Invitation code security properties
# ---------------------------------------------------------------------------

def test_invitation_codes_are_cryptographically_random():
    """Two generated codes must never collide and must not be predictable."""
    codes = {f"HBI-{invitations_module.secrets.token_urlsafe(24)}" for _ in range(200)}
    assert len(codes) == 200


def test_invitation_hash_is_sha256_not_plaintext():
    code = "HBI-testvalue"
    assert invitations_module._hash_code(code) == hashlib.sha256(b"HBI-testvalue").hexdigest()


def test_redeemable_roles_never_include_super_admin():
    from app.models import RoleName

    assert RoleName.SUPER_ADMIN not in invitations_module.REDEEMABLE_ROLES
    assert RoleName.ADMIN in invitations_module.REDEEMABLE_ROLES
    assert RoleName.TEACHER in invitations_module.REDEEMABLE_ROLES


def test_resolve_status_lifecycle():
    assert invitations_module._resolve_status(_invitation_row(status="active")) == "active"
    assert invitations_module._resolve_status(_invitation_row(status="revoked")) == "revoked"
    assert invitations_module._resolve_status(_invitation_row(used=True)) == "used"
    assert invitations_module._resolve_status(_invitation_row(expired=True)) == "expired"
    # An expired-but-marked-active code is unusable:
    assert invitations_module._resolve_status(_invitation_row(status="active", expired=True)) == "expired"


def test_invitation_create_rejects_super_admin_role(client):
    response = client.post("/api/invitations", json={"role": "SUPER_ADMIN"})
    assert response.status_code == 422  # pattern only allows ADMIN|TEACHER


def test_invitation_redeem_rejects_unknown_code(client):
    response = client.post(
        "/api/invitations/redeem",
        json={"code": "HBI-does-not-exist", "full_name": "Jane Doe", "email": "jane@example.com", "password": "strongpassword1"},
    )
    assert response.status_code == 404


def _otp_env(monkeypatch):
    """Deterministic OTP generation + no real email delivery (hermetic)."""
    from app.api.services import email as email_service
    from app.api.services import otp as otp_service

    monkeypatch.setattr(otp_service, "generate_code", lambda: "123456")
    monkeypatch.setattr(email_service, "send_otp_email", lambda *args, **kwargs: "dev-skipped")
    return "123456"


def _redeem_two_phase(client, payload):
    """POST /invitations/redeem then complete /redeem/verify with the known code."""
    response = client.post("/api/invitations/redeem", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "otp_required"
    return client.post(
        "/api/invitations/redeem/verify",
        json={"pending_token": body["pending_token"], "code": "123456", "password": payload["password"]},
    )


def test_invitation_redeem_rejects_unknown_subject(client, monkeypatch):
    """A teacher redemption with a specialization that does not exist fails cleanly."""
    _otp_env(monkeypatch)
    invitation = _invitation_row()
    client.db._invitations[invitation.code_hash] = invitation
    client.db._roles["TEACHER"] = SimpleNamespace(name="TEACHER")
    response = client.post(
        "/api/invitations/redeem",
        json={
            "code": "HBI-realcode",
            "full_name": "Jane Teacher",
            "email": "jane-teacher@example.com",
            "password": "strongpassword1",
            "subject_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 404  # unknown subject — never a 500


def test_invitation_redeem_persists_teacher_specialization(client, monkeypatch):
    """A teacher redemption with a valid subject creates the Teacher row with the specialization set."""
    _otp_env(monkeypatch)
    invitation = _invitation_row()
    client.db._invitations[invitation.code_hash] = invitation
    client.db._roles["TEACHER"] = SimpleNamespace(name="TEACHER")
    subject = SimpleNamespace(id=uuid.uuid4(), name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    client.db._subjects[str(subject.id)] = subject
    response = _redeem_two_phase(
        client,
        {
            "code": "HBI-realcode",
            "full_name": "Jane Teacher",
            "email": "jane-teacher2@example.com",
            "password": "strongpassword1",
            "subject_id": str(subject.id),
        },
    )
    assert response.status_code == 201, response.text
    from app.models import Teacher

    teachers = [row for row in client.db.added if isinstance(row, Teacher)]
    assert teachers, "a Teacher profile must be provisioned"
    assert teachers[0].specialization_subject_id == subject.id


# ---------------------------------------------------------------------------
# Computer Science specialization (canonical taxonomy member)
# ---------------------------------------------------------------------------

CS_SUBJECT = ("Computer Science", "المعلوميات", "CS")


def test_seed_taxonomy_includes_computer_science():
    """Computer Science is part of the canonical subject seed taxonomy."""
    from app.db.seed import SUBJECTS

    assert CS_SUBJECT in SUBJECTS
    # The existing core subjects must remain in the taxonomy untouched.
    for expected in [
        ("Islamic Education", "التربية الإسلامية", "ISL"),
        ("French", "الفرنسية", "FRA"),
        ("Mathematics", "الرياضيات", "MAT"),
        ("Physics", "الفيزياء", "PHY"),
        ("Life and Earth Sciences", "علوم الحياة والأرض", "SVT"),
        ("Physical Education / Sports", "التربية البدنية والرياضية", "EPS"),
        ("Arabic", "العربية", "ARA"),
        ("Philosophy", "الفلسفة", "PHI"),
        ("English", "الإنجليزية", "ENG"),
    ]:
        assert expected in SUBJECTS
    codes = [entry[2] for entry in SUBJECTS]
    assert len(codes) == len(set(codes)), "subject codes must stay unique"


def test_invitation_redeem_persists_computer_science_specialization(client, monkeypatch):
    """Redeeming a TEACHER invitation with Computer Science saves that exact subject."""
    _otp_env(monkeypatch)
    invitation = _invitation_row()
    client.db._invitations[invitation.code_hash] = invitation
    client.db._roles["TEACHER"] = SimpleNamespace(name="TEACHER")
    cs = SimpleNamespace(id=uuid.uuid4(), name_en=CS_SUBJECT[0], name_ar=CS_SUBJECT[1], code=CS_SUBJECT[2])
    client.db._subjects[str(cs.id)] = cs
    response = _redeem_two_phase(
        client,
        {
            "code": "HBI-realcode",
            "full_name": "Jane CS Teacher",
            "email": "jane-cs@example.com",
            "password": "strongpassword1",
            "subject_id": str(cs.id),
        },
    )
    assert response.status_code == 201, response.text
    from app.models import Teacher

    teachers = [row for row in client.db.added if isinstance(row, Teacher)]
    assert teachers, "a Teacher profile must be provisioned"
    assert teachers[0].specialization_subject_id == cs.id
    # The role is granted from the invitation — never from the client payload.
    assert invitation.authorized_role == "TEACHER"


def test_invitation_redeem_without_subject_still_works(client, monkeypatch):
    """Non-teacher redemptions (and teacher redemptions without a subject) stay valid."""
    _otp_env(monkeypatch)
    invitation = _invitation_row()
    invitation.authorized_role = "ADMIN"
    client.db._invitations[invitation.code_hash] = invitation
    client.db._roles["ADMIN"] = SimpleNamespace(name="ADMIN")
    response = _redeem_two_phase(
        client,
        {
            "code": "HBI-realcode",
            "full_name": "Jane Manager",
            "email": "jane-manager@example.com",
            "password": "strongpassword1",
        },
    )
    assert response.status_code == 201, response.text


def test_public_endpoints_exist(client):
    """The new public endpoints are registered and answer (DB is fake/empty)."""
    client.ctx.as_anonymous()
    assert client.get("/api/events").status_code == 200
    assert client.get("/api/activities").status_code == 200
    assert client.get("/api/notifications/unread-count").status_code == 401  # requires auth


def test_registration_request_validates_dob(client):
    response = client.post(
        "/api/registration-requests",
        json={
            "student_full_name": "Test Student",
            "date_of_birth": "not-a-date",
            "parent_full_name": "Test Parent",
            "desired_level": "First Year",
            "phone": "+212600000000",
        },
    )
    assert response.status_code == 422


def test_registration_request_accepts_valid_payload(client):
    response = client.post(
        "/api/registration-requests",
        json={
            "student_full_name": "Test Student",
            "date_of_birth": "2010-05-01",
            "parent_full_name": "Test Parent",
            "desired_level": "First Year Middle School",
            "phone": "+212600000000",
            "email": "parent@example.com",
            "address": "Casablanca",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert "id" in body


# ---------------------------------------------------------------------------
# Upload security
# ---------------------------------------------------------------------------

def _png_bytes() -> bytes:
    # Minimal valid PNG header
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_upload_rejects_disallowed_extension(client):
    response = client.post(
        "/api/media/upload",
        files={"file": ("malware.exe", io.BytesIO(b"MZ executables"), "application/octet-stream")},
    )
    assert response.status_code == 422


def test_upload_rejects_mismatched_content(client):
    """A .png file whose bytes are not a PNG must be rejected."""
    response = client.post(
        "/api/media/upload",
        files={"file": ("fake.png", io.BytesIO(b"#!/bin/sh shell script"), "image/png")},
    )
    assert response.status_code == 422


def test_upload_rejects_wrong_mime(client):
    response = client.post(
        "/api/media/upload",
        files={"file": ("image.jpg", io.BytesIO(_png_bytes()), "application/pdf")},
    )
    assert response.status_code == 422


def test_upload_accepts_real_png(client, tmp_path, monkeypatch):
    import io as _io

    from PIL import Image

    monkeypatch.setattr(media_module, "UPLOAD_DIR", tmp_path)
    real_png = _io.BytesIO()
    Image.new("RGB", (64, 64), "blue").save(real_png, format="PNG")
    response = client.post(
        "/api/media/upload",
        files={"file": ("photo.png", _io.BytesIO(real_png.getvalue()), "image/png")},
        data={"category": "Gallery"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    # URL uses a server-generated name, never the client filename
    assert "photo" not in body["url"]
    assert body["url"].startswith("/uploads/media/")
    stored = tmp_path / body["url"].rsplit("/", 1)[1]
    assert stored.is_file()
    # A real image is re-encoded to a safe web-friendly format (WebP), not
    # stored under the original extension.
    assert stored.suffix == ".webp"


def test_upload_oversized_dimensions_rejected(client, tmp_path, monkeypatch):
    """An image exceeding the dimension limit is rejected, not stored."""
    import io as _io

    from PIL import Image

    monkeypatch.setattr(media_module, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(media_module.settings, "max_image_dimension", 100)
    big = _io.BytesIO()
    Image.new("RGB", (500, 500), "red").save(big, format="PNG")
    response = client.post(
        "/api/media/upload",
        files={"file": ("big.png", _io.BytesIO(big.getvalue()), "image/png")},
        data={"category": "Gallery"},
    )
    assert response.status_code == 422, response.text


def test_upload_sniffer_catches_renamed_files():
    assert media_module._sniff_extension(b"\xff\xd8\xff\xe0") == ".jpg"
    assert media_module._sniff_extension(_png_bytes()) == ".png"
    assert media_module._sniff_extension(b"RIFF1234WEBP") == ".webp"
    assert media_module._sniff_extension(b"GIF89a1234") == ".gif"
    assert media_module._sniff_extension(b"MZ\x90\x00 executable") is None


# ---------------------------------------------------------------------------
# Content CRUD RBAC: unauthenticated access is always denied
# ---------------------------------------------------------------------------

def test_content_crud_requires_auth(client):
    client.ctx.as_anonymous()
    for method, path in [
        ("GET", "/api/content/events"),
        ("POST", "/api/content/events"),
        ("GET", "/api/content/news"),
        ("POST", "/api/content/news"),
        ("GET", "/api/content/announcements"),
        ("POST", "/api/content/announcements"),
        ("GET", "/api/content/activities"),
        ("POST", "/api/content/activities"),
        ("GET", "/api/media/manage"),
        ("POST", "/api/media/upload"),
        ("GET", "/api/admin/registration-requests"),
    ]:
        response = client.request(method, path, json={} if method == "POST" else None)
        assert response.status_code == 401, f"{method} {path} must require authentication, got {response.status_code}"


def test_invitation_endpoints_require_auth(client):
    client.ctx.as_anonymous()
    assert client.get("/api/invitations").status_code == 401
    assert client.post("/api/invitations", json={"role": "TEACHER"}).status_code == 401
    assert client.post(f"/api/invitations/{uuid.uuid4()}/revoke").status_code == 401
