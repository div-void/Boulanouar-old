"""Regression tests for the email OTP system, the Brevo SMTP delivery service,
the OTP-gated authentication flows (student registration, staff onboarding,
password reset, email change), OAuth student-onboarding gating and the
academic branch model.

Hermetic: SQLite in-memory databases, monkeypatched OTP generation and a
monkeypatched SMTP layer — no real emails, no network, no real codes in
output.
"""

from __future__ import annotations

import json
import smtplib
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models as models
from app.api.routes import academic as academic_routes
from app.api.routes import auth as auth_routes
from app.api.routes import invitations as invitation_routes
from app.api.services import email as email_service
from app.api.services import otp as otp_service
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base

OTP_CODE = "123456"


@pytest.fixture()
def otp_env(monkeypatch):
    """Deterministic codes + no real email delivery."""
    monkeypatch.setattr(otp_service, "generate_code", lambda: OTP_CODE)
    monkeypatch.setattr(email_service, "send_otp_email", lambda *args, **kwargs: "dev-skipped")
    return OTP_CODE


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


def _make_world(db, *, requires_branch_level=False):
    """Minimal academic world; returns a namespace of handles."""
    roles = {}
    for name in ("SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"):
        role = models.Role(name=name)
        db.add(role)
        roles[name] = role
    db.flush()

    def user(role_name, email):
        u = models.User(email=email, full_name=email.split("@")[0], password_hash="x", role=roles[role_name])
        db.add(u)
        db.flush()
        return u

    year = models.AcademicYear(name="2026/2027", is_active=True)
    db.add(year)
    level = models.EducationLevel(name_en="First Middle School", name_ar="السنة الأولى إعدادي", stage="middle", code="1AC", requires_branch=requires_branch_level)
    db.add(level)
    db.flush()
    branch = None
    if requires_branch_level:
        branch = models.AcademicBranch(name_en="Sciences", name_ar="العلوم", code="SCI", level_id=level.id)
        db.add(branch)
        db.flush()
    klass = models.Class(name="1AC1", level_id=level.id, academic_year_id=year.id, branch_id=branch.id if branch else None)
    db.add(klass)
    db.flush()
    db.commit()

    import types

    return types.SimpleNamespace(
        roles=roles, year=year, level=level, klass=klass, branch=branch,
        admin=user("ADMIN", "admin@example.com"),
        user=user("USER", "user@example.com"),
    )


# ---------------------------------------------------------------------------
# OTP lifecycle
# ---------------------------------------------------------------------------


class TestOtpLifecycle:
    def test_code_is_six_digits_and_stored_hashed(self, db):
        challenge, code = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert len(code) == 6 and code.isdigit()
        assert challenge.code_hash != code
        assert len(challenge.code_hash) == 64  # HMAC-SHA256 hex
        # The plaintext is not persisted anywhere on the row.
        assert code not in str(challenge.__dict__)

    def test_exact_five_minute_expiry(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_ttl_seconds", 300)
        challenge, _code = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert challenge.expires_at > datetime.now(timezone.utc) + timedelta(seconds=290)
        assert challenge.expires_at <= datetime.now(timezone.utc) + timedelta(seconds=301)

        # Just past the 5-minute mark the code is expired.
        monkeypatch.setattr(otp_service, "generate_code", lambda: "654321")
        challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.add(challenge)
        db.commit()
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code="654321")
        assert exc_info.value.reason == "expired"
        assert exc_info.value.status_code == 410

    def test_resend_cooldown_is_sixty_seconds(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 60)
        otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert exc_info.value.reason == "cooldown"
        assert exc_info.value.status_code == 429
        assert exc_info.value.retry_after is not None and 0 < exc_info.value.retry_after <= 60

    def test_cooldown_expires_after_sixty_seconds(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 60)
        challenge, _ = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        challenge.created_at = datetime.now(timezone.utc) - timedelta(seconds=61)
        db.add(challenge)
        db.commit()
        # A new request is allowed once the cooldown has elapsed.
        _second, code2 = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert code2

    def test_issuance_limit_five_per_rolling_window(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_max_issuance_requests", 5)
        monkeypatch.setattr(settings, "otp_issuance_window_seconds", 3600)
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 0)
        for _ in range(5):
            otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert exc_info.value.reason == "limit_reached"
        assert exc_info.value.status_code == 429

    def test_issuance_window_is_rolling(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_max_issuance_requests", 5)
        monkeypatch.setattr(settings, "otp_issuance_window_seconds", 3600)
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 0)
        for _ in range(5):
            otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        with pytest.raises(otp_service.OtpError):
            otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        # Age the oldest challenge beyond the window: a new request is allowed
        # (the window slides — it never resets on its own).
        oldest = db.scalar(
            select(models.OtpChallenge).where(
                models.OtpChallenge.email == "a@example.com",
                models.OtpChallenge.purpose == otp_service.PURPOSE_REGISTRATION,
            ).order_by(models.OtpChallenge.created_at.asc())
        )
        oldest.created_at = datetime.now(timezone.utc) - timedelta(seconds=3601)
        db.add(oldest)
        db.commit()
        _challenge, code = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        assert code

    def test_five_failed_attempts_invalidate_the_otp(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_max_verify_attempts", 5)
        otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        for attempt in range(1, 6):
            with pytest.raises(otp_service.OtpError) as exc_info:
                otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code="000000")
            assert exc_info.value.reason == "invalid"
        # The OTP was invalidated by the fifth wrong code — even the correct
        # code is refused afterwards.
        challenge = db.scalar(select(models.OtpChallenge).where(models.OtpChallenge.email == "a@example.com"))
        assert challenge.revoked_at is not None
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code=OTP_CODE)
        assert exc_info.value.reason == "used"
        assert exc_info.value.status_code == 410

    def test_successful_verification_consumes_the_code(self, db, otp_env):
        otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        challenge = otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code=OTP_CODE)
        assert challenge.consumed_at is not None
        # A consumed code can never be reused.
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code=OTP_CODE)
        assert exc_info.value.reason == "used"
        assert exc_info.value.status_code == 410

    def test_resend_replaces_the_previous_active_code(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 0)
        _first, _ = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        _second, _ = otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        rows = db.scalars(
            select(models.OtpChallenge).where(
                models.OtpChallenge.email == "a@example.com",
                models.OtpChallenge.purpose == otp_service.PURPOSE_REGISTRATION,
            )
        ).all()
        assert len(rows) == 2
        active = [r for r in rows if r.revoked_at is None and r.consumed_at is None]
        assert len(active) == 1

    def test_purpose_separation(self, db, otp_env):
        otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        # A registration code can never authorize a password reset.
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.verify_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_PASSWORD_RESET, code=OTP_CODE)
        assert exc_info.value.reason == "invalid"

    def test_unknown_purpose_rejected(self, db):
        with pytest.raises(otp_service.OtpError) as exc_info:
            otp_service.issue_otp(db, email="a@example.com", purpose="not-a-purpose")
        assert exc_info.value.reason == "invalid_purpose"

    def test_concurrent_verification_consumes_exactly_once(self, db, otp_env, tmp_path):
        """Four racing verifications of the same code: exactly one succeeds.
        Uses a file-based SQLite with one connection per thread and a busy
        timeout so the second writer waits for the first transaction (on
        PostgreSQL the SELECT ... FOR UPDATE row lock provides the same
        serialization)."""
        engine = create_engine(
            f"sqlite+pysqlite:///{tmp_path}/otp_verify.db",
            connect_args={"timeout": 10},
        )
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)

        seed = factory()
        otp_service.issue_otp(seed, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        seed.commit()
        seed.close()

        barrier = threading.Barrier(4)
        results: list[str] = []
        errors: list[str] = []
        lock = threading.Lock()

        def attempt():
            session = factory()
            try:
                barrier.wait(timeout=10)
                try:
                    otp_service.verify_otp(session, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION, code=OTP_CODE)
                    session.commit()
                    with lock:
                        results.append("ok")
                except otp_service.OtpError as error:
                    session.rollback()
                    with lock:
                        errors.append(error.reason)
            finally:
                session.close()

        threads = [threading.Thread(target=attempt) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        engine.dispose()
        assert len(results) == 1
        assert len(errors) == 3

    def test_concurrent_issuance_respects_the_limit(self, db, otp_env, monkeypatch, tmp_path):
        """Eight racing requests for the same email + purpose may not exceed
        the issuance limit. The production guarantee comes from the PostgreSQL
        advisory lock (see otp_service.issue_otp); on SQLite we verify the
        rejection path under a racing load: with the limit already reached,
        concurrent requests must all be rejected and none may insert."""
        monkeypatch.setattr(settings, "otp_max_issuance_requests", 5)
        monkeypatch.setattr(settings, "otp_issuance_window_seconds", 3600)
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 0)

        engine = create_engine(f"sqlite+pysqlite:///{tmp_path}/otp_test.db")
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        # The limit is already reached with committed rows.
        for _ in range(5):
            session = factory()
            otp_service.issue_otp(session, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
            session.commit()
            session.close()

        barrier = threading.Barrier(8)
        errors: list[str] = []
        lock = threading.Lock()

        def attempt():
            session = factory()
            try:
                barrier.wait(timeout=10)
                try:
                    otp_service.issue_otp(session, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
                    session.commit()
                except otp_service.OtpError as error:
                    session.rollback()
                    with lock:
                        errors.append(error.reason)
            finally:
                session.close()

        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        check = factory()
        rows = check.scalars(
            select(models.OtpChallenge).where(
                models.OtpChallenge.email == "a@example.com",
                models.OtpChallenge.purpose == otp_service.PURPOSE_REGISTRATION,
            )
        ).all()
        check.close()
        engine.dispose()
        assert len(rows) == 5  # no racing request slipped past the limit
        assert len(errors) == 8
        assert set(errors) == {"limit_reached"}

    def test_cleanup_removes_only_old_expired_challenges(self, db, monkeypatch):
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 0)
        old, _ = otp_service.issue_otp(db, email="old@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        old.expires_at = datetime.now(timezone.utc) - timedelta(days=40)
        old.consumed_at = datetime.now(timezone.utc) - timedelta(days=40)
        db.add(old)
        fresh, _ = otp_service.issue_otp(db, email="fresh@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        db.commit()

        removed = otp_service.cleanup_expired_otps(db)
        assert removed == 1
        remaining = db.scalars(select(models.OtpChallenge)).all()
        assert len(remaining) == 1
        assert remaining[0].id == fresh.id

    def test_challenges_persist_in_the_database(self, db, otp_env):
        """OTP state lives in PostgreSQL (not in-memory) so limits hold across
        workers: a second session sees the same challenge."""
        otp_service.issue_otp(db, email="a@example.com", purpose=otp_service.PURPOSE_REGISTRATION)
        db.commit()
        engine = db.get_bind()
        other = sessionmaker(bind=engine, expire_on_commit=False)()
        rows = other.scalars(
            select(models.OtpChallenge).where(models.OtpChallenge.email == "a@example.com")
        ).all()
        assert len(rows) == 1
        other.close()


# ---------------------------------------------------------------------------
# Email delivery (Brevo SMTP)
# ---------------------------------------------------------------------------


class TestEmailDelivery:
    @pytest.fixture(autouse=True)
    def _smtp_configured(self, monkeypatch):
        """Configure fake Brevo SMTP credentials for every delivery test."""
        monkeypatch.setattr(settings, "smtp_host", "smtp-relay.brevo.com", raising=False)
        monkeypatch.setattr(settings, "smtp_port", 587, raising=False)
        monkeypatch.setattr(settings, "smtp_username", "smtp-user@example.com", raising=False)
        monkeypatch.setattr(settings, "smtp_password", "smtp-password", raising=False)
        monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.com", raising=False)
        monkeypatch.setattr(settings, "smtp_from_name", "HBI Institution", raising=False)
        monkeypatch.setattr(settings, "environment", "development", raising=False)

    def test_send_email_uses_brevo_smtp_with_starttls(self, monkeypatch):
        captured = {}

        class FakeSMTP:
            def __init__(self, host, port, timeout=None):
                captured.update(host=host, port=port, timeout=timeout)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                captured["closed"] = True

            def ehlo(self):
                captured["ehlo"] = captured.get("ehlo", 0) + 1

            def starttls(self, context=None):
                captured["starttls"] = context is not None

            def login(self, username, password):
                captured.update(username=username, password=password)

            def send_message(self, message):
                captured["message"] = message

        monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
        message_id = email_service.send_email(
            to="user@example.com",
            subject="Subject",
            html="<p>hi</p>",
            plain="hi",
        )

        assert captured["host"] == "smtp-relay.brevo.com"
        assert captured["port"] == 587
        assert captured["timeout"] == email_service.SMTP_TIMEOUT_SECONDS
        assert captured["starttls"] is True
        assert captured["ehlo"] == 2
        assert captured["username"] == "smtp-user@example.com"
        assert captured["password"] == "smtp-password"
        assert captured["closed"] is True

        message = captured["message"]
        assert message["From"] == "HBI Institution <noreply@example.com>"
        assert message["To"] == "user@example.com"
        assert message["Subject"] == "Subject"
        assert message_id == str(message["Message-ID"])
        assert "hi" in message.get_body(preferencelist=("plain",)).get_content()
        assert "<p>hi</p>" in message.get_body(preferencelist=("html",)).get_content()

    def test_send_email_uses_implicit_tls_on_port_465(self, monkeypatch):
        captured = {}

        class FakeSMTPSSL:
            def __init__(self, host, port, timeout=None, context=None):
                captured.update(host=host, port=port, timeout=timeout, context=context is not None)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def ehlo(self):
                pass

            def login(self, username, password):
                captured.update(username=username, password=password)

            def send_message(self, message):
                captured["message"] = message

        monkeypatch.setattr(settings, "smtp_port", 465, raising=False)
        monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", FakeSMTPSSL)
        email_service.send_email(to="user@example.com", subject="s", html="h", plain="p")

        assert captured["host"] == "smtp-relay.brevo.com"
        assert captured["port"] == 465
        assert captured["context"] is True
        assert "starttls" not in captured

    def test_send_email_timeout_raises_delivery_error(self, monkeypatch):
        class TimeoutSMTP:
            def __init__(self, *args, **kwargs):
                raise TimeoutError("slow")

        monkeypatch.setattr(email_service.smtplib, "SMTP", TimeoutSMTP)
        with pytest.raises(email_service.EmailDeliveryError) as exc_info:
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert "timeout" in str(exc_info.value)

    def test_send_email_auth_failure_raises_delivery_error(self, monkeypatch):
        class AuthSMTP:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def ehlo(self):
                pass

            def starttls(self, context=None):
                pass

            def login(self, username, password):
                raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

            def send_message(self, message):
                pass

        monkeypatch.setattr(email_service.smtplib, "SMTP", AuthSMTP)
        with pytest.raises(email_service.EmailDeliveryError) as exc_info:
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert "authentication" in str(exc_info.value)

    def test_send_email_recipient_rejected_raises_delivery_error(self, monkeypatch):
        class RecipientSMTP:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def ehlo(self):
                pass

            def starttls(self, context=None):
                pass

            def login(self, username, password):
                pass

            def send_message(self, message):
                raise smtplib.SMTPRecipientsRefused({})

        monkeypatch.setattr(email_service.smtplib, "SMTP", RecipientSMTP)
        with pytest.raises(email_service.EmailDeliveryError) as exc_info:
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert "recipient" in str(exc_info.value)

    def test_send_email_provider_error_raises_delivery_error(self, monkeypatch):
        class ErrorSMTP:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def ehlo(self):
                pass

            def starttls(self, context=None):
                pass

            def login(self, username, password):
                pass

            def send_message(self, message):
                raise smtplib.SMTPDataError(550, b"rejected")

        monkeypatch.setattr(email_service.smtplib, "SMTP", ErrorSMTP)
        with pytest.raises(email_service.EmailDeliveryError) as exc_info:
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert "provider request failed" in str(exc_info.value)

    def test_dev_mode_skips_without_host(self, monkeypatch, caplog):
        monkeypatch.setattr(settings, "smtp_host", "", raising=False)
        monkeypatch.setattr(settings, "environment", "development", raising=False)
        calls = []
        monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *a, **k: calls.append(1))
        with caplog.at_level("INFO"):
            result = email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert result == "dev-skipped"
        assert calls == []  # no network call
        # The log line never contains message content.
        assert "hi" not in caplog.text

    def test_dev_mode_skips_without_sender_email(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_from_email", "", raising=False)
        monkeypatch.setattr(settings, "environment", "development", raising=False)
        calls = []
        monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *a, **k: calls.append(1))
        result = email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")
        assert result == "dev-skipped"
        assert calls == []

    def test_production_fails_without_host(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "", raising=False)
        monkeypatch.setattr(settings, "environment", "production", raising=False)
        with pytest.raises(email_service.EmailDeliveryError):
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")

    def test_production_fails_without_password(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_password", "", raising=False)
        monkeypatch.setattr(settings, "environment", "production", raising=False)
        with pytest.raises(email_service.EmailDeliveryError):
            email_service.send_email(to="u@example.com", subject="s", html="h", plain="p")

    def test_otp_email_carries_institution_name_code_and_expiry(self, db, monkeypatch):
        _make_world(db)
        db.add(models.SiteSettings(institution_name="Test Institution", tagline="t"))
        db.commit()
        captured = {}

        def fake_send(**kwargs):
            captured.update(kwargs)
            return "msg-9"

        monkeypatch.setattr(email_service, "send_email", fake_send)
        email_service.send_otp_email(db, email="u@example.com", code=OTP_CODE, purpose=otp_service.PURPOSE_REGISTRATION, ttl_seconds=300)
        assert "Test Institution" in captured["subject"]
        assert OTP_CODE in captured["html"]
        assert OTP_CODE in captured["plain"]
        assert "5 minutes" in captured["plain"]
        assert "Test Institution" in captured["html"]


# ---------------------------------------------------------------------------
# OTP-gated authentication flows (HTTP level)
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(db):
    import app.main as main_module

    main_module.app.dependency_overrides[__import__("app.db.session", fromlist=["get_db"]).get_db] = lambda: db
    yield TestClient(main_module.app, raise_server_exceptions=False)
    main_module.app.dependency_overrides.clear()


class TestOtpGatedFlows:
    def test_student_registration_requires_otp_before_account_creation(self, client, db, otp_env):
        world = _make_world(db)
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "New Student",
                "email": "new.student@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "otp_required"
        # No account before verification.
        assert db.scalar(select(models.User).where(models.User.email == "new.student@example.com")) is None

        verify = client.post(
            "/api/auth/register/verify",
            json={"code": OTP_CODE, "pending_token": body["pending_token"]},
        )
        assert verify.status_code == 201, verify.text
        assert "access_token" in verify.json()
        user = db.scalar(select(models.User).where(models.User.email == "new.student@example.com"))
        assert user is not None
        assert user.role.name == "STUDENT"
        assert user.email_verified is True
        enrollment = db.scalar(select(models.Enrollment).join(models.Student, models.Enrollment.student_id == models.Student.id).where(models.Student.user_id == user.id))
        assert enrollment is not None
        assert enrollment.class_id == world.klass.id

    def test_student_registration_wrong_code_creates_no_account(self, client, db, otp_env):
        world = _make_world(db)
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Wrong Code",
                "email": "wrong@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        body = response.json()
        verify = client.post("/api/auth/register/verify", json={"code": "000000", "pending_token": body["pending_token"]})
        assert verify.status_code == 400
        assert db.scalar(select(models.User).where(models.User.email == "wrong@example.com")) is None

    def test_student_registration_expired_otp_rejected(self, client, db, otp_env, monkeypatch):
        world = _make_world(db)
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Expired Code",
                "email": "expired@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        body = response.json()
        challenge = db.scalar(select(models.OtpChallenge))
        challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.add(challenge)
        db.commit()
        verify = client.post("/api/auth/register/verify", json={"code": OTP_CODE, "pending_token": body["pending_token"]})
        assert verify.status_code == 410
        assert db.scalar(select(models.User).where(models.User.email == "expired@example.com")) is None

    def test_password_reset_flow_with_otp(self, client, db, otp_env):
        role = models.Role(name="USER")
        db.add(role)
        db.flush()
        user = models.User(email="reset@example.com", full_name="R", password_hash=hash_password("oldpassword1"), role=role)
        db.add(user)
        db.commit()

        response = client.post("/api/auth/forgot-password", json={"email": "reset@example.com"})
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

        reset = client.post(
            "/api/auth/reset-password",
            json={"email": "reset@example.com", "code": OTP_CODE, "new_password": "newpassword1"},
        )
        assert reset.status_code == 200, reset.text
        db.refresh(user)
        from app.core.security import verify_password

        assert verify_password("newpassword1", user.password_hash)

        # The consumed code cannot be reused.
        again = client.post(
            "/api/auth/reset-password",
            json={"email": "reset@example.com", "code": OTP_CODE, "new_password": "anotherpass1"},
        )
        assert again.status_code == 410

    def _seed_user(self, db, email="reset@example.com", password="oldpassword1"):
        from app.core.security import hash_password

        role = models.Role(name="USER")
        db.add(role)
        db.flush()
        user = models.User(email=email, full_name="R", password_hash=hash_password(password), role=role)
        db.add(user)
        db.commit()
        return user

    def test_reset_password_with_valid_otp(self, client, db, otp_env):
        """A valid OTP completes the reset and changes the password."""
        from app.core.security import verify_password

        user = self._seed_user(db)
        assert client.post("/api/auth/forgot-password", json={"email": user.email}).status_code == 200

        reset = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "brand-new-pass1"},
        )
        assert reset.status_code == 200, reset.text
        db.refresh(user)
        assert verify_password("brand-new-pass1", user.password_hash)
        assert not verify_password("oldpassword1", user.password_hash)

    def test_reset_password_returns_working_tokens(self, client, db, otp_env):
        """A successful reset issues a real token pair that authenticates the
        user immediately — no separate login step."""
        from app.core.security import decode_token

        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})
        reset = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "brand-new-pass1"},
        )
        assert reset.status_code == 200, reset.text
        body = reset.json()
        assert "access_token" in body and "refresh_token" in body
        # The issued access token authenticates the user against a protected route.
        claims = decode_token(body["access_token"])
        assert claims["sub"] == str(user.id)
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
        assert me.status_code == 200
        assert me.json()["id"] == str(user.id)

    def test_reset_password_failure_issues_no_tokens(self, client, db, otp_env):
        """A failed reset (wrong code) must never issue tokens or sign the user in."""
        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})
        reset = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": "000000", "new_password": "brand-new-pass1"},
        )
        assert reset.status_code == 400
        assert "access_token" not in reset.json()

    def test_reset_password_with_invalid_otp(self, client, db, otp_env):
        """A wrong code is rejected with 400 — never a 422."""
        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})
        reset = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": "000000", "new_password": "brand-new-pass1"},
        )
        assert reset.status_code == 400
        assert reset.json()["detail"] == "Invalid or expired verification code"

    def test_reset_password_with_expired_otp(self, client, db, otp_env):
        """An OTP past its 5-minute TTL is rejected with 410."""
        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})
        challenge = db.scalar(select(models.OtpChallenge))
        challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.add(challenge)
        db.commit()
        reset = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "brand-new-pass1"},
        )
        assert reset.status_code == 410

    def test_reset_password_reusing_consumed_otp(self, client, db, otp_env):
        """A consumed OTP is single-use: a second reset attempt is rejected."""
        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})
        first = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "brand-new-pass1"},
        )
        assert first.status_code == 200, first.text
        second = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "another-pass1"},
        )
        assert second.status_code == 410
        # The first password still stands — the reused code changed nothing.
        from app.core.security import verify_password

        db.refresh(user)
        assert verify_password("brand-new-pass1", user.password_hash)

    def test_reset_password_rejects_mismatched_fields(self, client, db, otp_env):
        """Invalid request fields (empty/short password) are a 422 validation
        error — distinct from an OTP failure. This is the regression guard for
        the frontend bug that mapped 422 to "Invalid verification code"."""
        user = self._seed_user(db)
        client.post("/api/auth/forgot-password", json={"email": user.email})

        empty = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": ""},
        )
        assert empty.status_code == 422
        # The 422 is a field-validation error, NOT an OTP rejection.
        assert empty.json()["detail"][0]["loc"] == ["body", "new_password"]

        short = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "code": OTP_CODE, "new_password": "short"},
        )
        assert short.status_code == 422

        missing_code = client.post(
            "/api/auth/reset-password",
            json={"email": user.email, "new_password": "brand-new-pass1"},
        )
        assert missing_code.status_code == 422
        assert missing_code.json()["detail"][0]["loc"] == ["body", "code"]

    def test_password_reset_is_neutral_for_unknown_email(self, client, db, otp_env):
        response = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        reset = client.post(
            "/api/auth/reset-password",
            json={"email": "nobody@example.com", "code": OTP_CODE, "new_password": "newpassword1"},
        )
        assert reset.status_code == 400  # generic — no account enumeration

    def test_change_email_flow_with_otp(self, client, db, otp_env):
        role = models.Role(name="USER")
        db.add(role)
        db.flush()
        user = models.User(email="before@example.com", full_name="B", password_hash="x", role=role)
        db.add(user)
        db.commit()
        from app.api.deps import current_user

        client.app.dependency_overrides[current_user] = lambda: user
        try:
            response = client.post("/api/auth/change-email", json={"new_email": "after@example.com"})
            assert response.status_code == 200
            assert response.json()["status"] == "otp_required"
            db.refresh(user)
            assert user.email == "before@example.com"  # unchanged until verification

            verify = client.post("/api/auth/email-change/verify", json={"new_email": "after@example.com", "code": OTP_CODE})
            assert verify.status_code == 200, verify.text
            db.refresh(user)
            assert user.email == "after@example.com"
            assert user.email_verified is True
        finally:
            client.app.dependency_overrides.pop(current_user, None)

    def test_otp_request_enforces_cooldown_and_limit(self, client, db, otp_env, monkeypatch):
        monkeypatch.setattr(settings, "otp_resend_cooldown_seconds", 60)
        monkeypatch.setattr(settings, "otp_max_issuance_requests", 5)
        first = client.post("/api/auth/otp/request", json={"email": "limit@example.com", "purpose": "password_reset"})
        assert first.status_code == 200
        second = client.post("/api/auth/otp/request", json={"email": "limit@example.com", "purpose": "password_reset"})
        assert second.status_code == 429
        assert second.json()["reason"] == "cooldown"
        assert "Retry-After" in second.headers

    def test_otp_never_leaks_the_code_in_responses(self, client, db, otp_env, monkeypatch):
        monkeypatch.setattr(settings, "email_dev_include_code", False, raising=False)
        world = _make_world(db)
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Leak Check",
                "email": "leak@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        assert OTP_CODE not in response.text
        forgot = client.post("/api/auth/forgot-password", json={"email": "leak@example.com"})
        assert OTP_CODE not in forgot.text


# ---------------------------------------------------------------------------
# OAuth student onboarding gating
# ---------------------------------------------------------------------------


class TestOAuthStudentGating:
    def _mock_google(self, monkeypatch, *, email="student@gmail.com", verified=True):
        from app.api.routes import auth as auth_module

        monkeypatch.setattr(settings, "oauth_google_client_id", "test-client-id", raising=False)
        monkeypatch.setattr(settings, "oauth_google_client_secret", "test-client-secret", raising=False)
        monkeypatch.setattr(auth_module, "_exchange_google_code", lambda code: {"access_token": "g-token"})
        monkeypatch.setattr(
            auth_module,
            "_fetch_google_identity",
            lambda access_token: auth_module.GoogleIdentity(subject="g-sub-1", email=email, full_name="G Student", email_verified=verified),
        )

    def _start_and_callback(self, client, monkeypatch, **params):
        start = client.get("/api/auth/oauth/google/start", params=params, follow_redirects=False)
        from urllib.parse import parse_qs, urlparse

        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        return client.get(
            "/api/auth/oauth/google/callback",
            params={"code": "abc", "state": state},
            follow_redirects=False,
        )

    def test_google_student_without_info_redirects_to_onboarding(self, client, db, monkeypatch):
        self._mock_google(monkeypatch)
        _make_world(db)  # roles + base structure for the callback
        response = self._start_and_callback(client, monkeypatch, account_type="STUDENT")
        assert response.status_code == 303
        location = response.headers["location"]
        assert "/auth/student-onboarding" in location
        assert "onboarding=" in location
        # No tokens are issued before onboarding completes.
        assert "access_token" not in location
        # A plain USER account was created (provider-verified email linking).
        user = db.scalar(select(models.User).where(models.User.email == "student@gmail.com"))
        assert user is not None
        assert user.role.name == "USER"
        assert user.student is None

    def test_facebook_student_is_blocked(self, client, db, monkeypatch):
        from app.api.routes import auth as auth_module

        monkeypatch.setattr(settings, "oauth_facebook_client_id", "test-client-id", raising=False)
        monkeypatch.setattr(settings, "oauth_facebook_client_secret", "test-client-secret", raising=False)
        monkeypatch.setattr(auth_module, "_facebook_callback", lambda *a, **k: {
            "sub": "fb-1", "email": "fb@example.com", "full_name": "FB", "email_verified": True, "provider": "facebook",
        })
        _make_world(db)
        start = client.get("/api/auth/oauth/facebook/start", params={"account_type": "STUDENT"}, follow_redirects=False)
        from urllib.parse import parse_qs, urlparse

        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        response = client.get(
            "/api/auth/oauth/facebook/callback",
            params={"code": "abc", "state": state},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert "oauth_error=student_onboarding_unsupported" in response.headers["location"]
        assert db.scalar(select(models.User).where(models.User.email == "fb@example.com")) is None

    def test_student_onboarding_completion_creates_enrollment(self, client, db, otp_env, monkeypatch):
        self._mock_google(monkeypatch)
        world = _make_world(db)  # roles + base structure for the callback
        response = self._start_and_callback(client, monkeypatch, account_type="STUDENT")
        from urllib.parse import parse_qs, urlparse

        fragment = parse_qs(urlparse(response.headers["location"]).fragment)
        onboarding_token = fragment["onboarding"][0]

        send = client.post("/api/auth/student-onboarding/send-code", json={"onboarding_token": onboarding_token})
        assert send.status_code == 200
        assert send.json()["status"] == "sent"
        complete = client.post(
            "/api/auth/student-onboarding/complete",
            json={
                "onboarding_token": onboarding_token,
                "code": OTP_CODE,
                "first_name": "Geo",
                "last_name": "Student",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        assert complete.status_code == 201, complete.text
        assert "access_token" in complete.json()
        user = db.scalar(select(models.User).where(models.User.email == "student@gmail.com"))
        assert user.role.name == "STUDENT"
        assert user.student is not None
        assert user.email_verified is True
        enrollment = db.scalar(select(models.Enrollment).join(models.Student, models.Enrollment.student_id == models.Student.id).where(models.Student.user_id == user.id))
        assert enrollment is not None
        assert enrollment.class_id == world.klass.id

    def test_onboarding_token_is_not_an_access_token(self, client, db, monkeypatch):
        """The onboarding handle must never authenticate: it cannot be used
        as a session before onboarding completes."""
        self._mock_google(monkeypatch)
        _make_world(db)  # roles + base structure for the callback
        response = self._start_and_callback(client, monkeypatch, account_type="STUDENT")
        from urllib.parse import parse_qs, urlparse

        fragment = parse_qs(urlparse(response.headers["location"]).fragment)
        onboarding_token = fragment["onboarding"][0]
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {onboarding_token}"})
        assert me.status_code == 401

    def test_complete_student_gets_direct_session(self, client, db, monkeypatch):
        """A Google sign-in as a student whose account already has a complete
        enrollment is a normal login — no onboarding redirect."""
        self._mock_google(monkeypatch)
        world = _make_world(db)
        role = db.scalar(select(models.Role).where(models.Role.name == "STUDENT"))
        user = models.User(email="student@gmail.com", full_name="G Student", password_hash="x", role=role)
        db.add(user)
        db.flush()
        student = models.Student(user_id=user.id, student_number="S-1")
        db.add(student)
        db.flush()
        db.add(models.Enrollment(student_id=student.id, class_id=world.klass.id, academic_year_id=world.year.id, status="active"))
        db.commit()

        response = self._start_and_callback(client, monkeypatch, account_type="STUDENT")
        assert response.status_code == 303
        assert "/auth/callback" in response.headers["location"]
        assert "access_token=" in response.headers["location"]

    def test_staff_account_cannot_onboard_as_student(self, client, db, monkeypatch):
        self._mock_google(monkeypatch)
        world = _make_world(db)
        role = db.scalar(select(models.Role).where(models.Role.name == "TEACHER"))
        db.add(models.User(email="student@gmail.com", full_name="T", password_hash="x", role=role))
        db.commit()
        response = self._start_and_callback(client, monkeypatch, account_type="STUDENT")
        assert "oauth_error=account_type_mismatch" in response.headers["location"]

    def test_apple_provider_is_gone(self, client):
        assert client.get("/api/auth/oauth/apple/status").status_code == 404
        assert client.get("/api/auth/oauth/apple/start", follow_redirects=False).status_code == 404


# ---------------------------------------------------------------------------
# Academic branches
# ---------------------------------------------------------------------------


class TestAcademicBranches:
    def _admin_client(self, client, db):
        from app.api.deps import current_user

        world = _make_world(db)
        client.app.dependency_overrides[current_user] = lambda: world.admin
        return world

    def test_branch_management_requires_admin(self, client, db):
        # Anonymous access is rejected before any handler runs.
        assert client.get("/api/academic/branches").status_code == 401

        world = _make_world(db)
        teacher_role = db.scalar(select(models.Role).where(models.Role.name == "TEACHER"))
        teacher = models.User(email="t@example.com", full_name="T", password_hash="x", role=teacher_role)
        db.add(teacher)
        db.commit()
        from app.api.deps import current_user

        client.app.dependency_overrides[current_user] = lambda: teacher
        try:
            assert client.get("/api/academic/branches").status_code == 403
        finally:
            client.app.dependency_overrides.pop(current_user, None)

    def test_branch_crud(self, client, db):
        world = self._admin_client(client, db)
        created = client.post(
            "/api/academic/branches",
            json={"name_en": "Sciences", "name_ar": "العلوم", "code": "SCI", "level_id": str(world.level.id)},
        )
        assert created.status_code == 201, created.text
        branch_id = created.json()["id"]

        listed = client.get(f"/api/academic/branches?level_id={world.level.id}")
        assert any(b["id"] == branch_id for b in listed.json())

        updated = client.patch(f"/api/academic/branches/{branch_id}", json={"is_active": False})
        assert updated.status_code == 200
        assert updated.json()["is_active"] is False
        # Inactive branches disappear from the level-filtered listing.
        listed = client.get(f"/api/academic/branches?level_id={world.level.id}")
        assert all(b["id"] != branch_id for b in listed.json())
        # ...but remain visible with include_inactive.
        listed = client.get(f"/api/academic/branches?level_id={world.level.id}&include_inactive=true")
        assert any(b["id"] == branch_id for b in listed.json())

        # Duplicate codes are rejected.
        dup = client.post(
            "/api/academic/branches",
            json={"name_en": "Sciences 2", "name_ar": "العلوم 2", "code": "SCI", "level_id": str(world.level.id)},
        )
        assert dup.status_code == 409

    def test_create_class_requires_branch_for_branch_level(self, client, db):
        world = self._admin_client(client, db)
        db.query(models.EducationLevel).update({models.EducationLevel.requires_branch: True})
        db.commit()
        response = client.post("/api/academic/classes", json={"name": "1AC2", "level_id": str(world.level.id)})
        assert response.status_code == 422

        branch = models.AcademicBranch(name_en="Sciences", name_ar="العلوم", code="SCI", level_id=world.level.id)
        db.add(branch)
        db.commit()
        created = client.post(
            "/api/academic/classes",
            json={"name": "1AC2", "level_id": str(world.level.id), "branch_id": str(branch.id)},
        )
        assert created.status_code == 201, created.text
        assert created.json()["branch"]["id"] == str(branch.id)

    def test_create_class_rejects_branch_from_another_level(self, client, db):
        world = self._admin_client(client, db)
        db.query(models.EducationLevel).update({models.EducationLevel.requires_branch: True})
        db.commit()
        other_level = models.EducationLevel(name_en="Other", name_ar="أخرى", stage="middle", code="9AC")
        db.add(other_level)
        db.flush()
        branch = models.AcademicBranch(name_en="Sciences", name_ar="العلوم", code="SCI", level_id=other_level.id)
        db.add(branch)
        db.commit()
        response = client.post(
            "/api/academic/classes",
            json={"name": "1AC2", "level_id": str(world.level.id), "branch_id": str(branch.id)},
        )
        assert response.status_code == 422

    def test_student_registration_requires_branch_for_branch_level(self, client, db, otp_env):
        world = self._admin_client(client, db)
        db.query(models.EducationLevel).update({models.EducationLevel.requires_branch: True})
        db.commit()
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Branch Student",
                "email": "branch@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(world.klass.id),
            },
        )
        assert response.status_code == 422

    def test_student_registration_rejects_branch_class_mismatch(self, client, db, otp_env):
        world = self._admin_client(client, db)
        db.query(models.EducationLevel).update({models.EducationLevel.requires_branch: True})
        db.commit()
        branch = models.AcademicBranch(name_en="Sciences", name_ar="العلوم", code="SCI", level_id=world.level.id)
        db.add(branch)
        db.flush()
        klass = models.Class(name="1AC2", level_id=world.level.id, academic_year_id=world.year.id, branch_id=branch.id)
        db.add(klass)
        db.commit()
        # The class belongs to the branch, but the request names no branch.
        response = client.post(
            "/api/auth/register",
            json={
                "full_name": "Mismatch Student",
                "email": "mismatch@example.com",
                "password": "strongpassword1",
                "requested_role": "STUDENT",
                "level_id": str(world.level.id),
                "class_id": str(klass.id),
            },
        )
        assert response.status_code == 422

    def test_teacher_assignment_requires_branch_for_branch_level(self, db, otp_env):
        world = _make_world(db, requires_branch_level=True)
        code = "HBI-branchcode"
        db.add(
            models.InvitationCode(
                code_hash=invitation_routes._hash_code(code),
                display_prefix="HBI-bran",
                authorized_role="TEACHER",
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                created_by_id=uuid.uuid4(),
            )
        )
        db.commit()
        subject = models.Subject(name_en="Mathematics", name_ar="الرياضيات", code="MAT")
        db.add(subject)
        db.commit()
        payload = invitation_routes.InvitationRedeem(
            code=code,
            full_name="Branch Teacher",
            email="branch.teacher@example.com",
            password="strongpassword1",
            subject_ids=[subject.id],
            level_ids=[world.level.id],
            assignments=[invitation_routes.AssignmentRequest(class_id=world.klass.id)],
        )
        # The class is branch-based but no branch was declared.
        with pytest.raises(Exception) as exc_info:
            invitation_routes.redeem_invitation(payload, request=SimpleNamespace(client=None), db=db)
        assert getattr(exc_info.value, "status_code", None) == 422

        payload.branch_ids = [world.branch.id]
        prepared = invitation_routes.redeem_invitation(payload, request=SimpleNamespace(client=None), db=db)
        assert prepared.status == "otp_required"
        result = invitation_routes.redeem_verify_invitation(
            invitation_routes.StaffOnboardingVerify(pending_token=prepared.pending_token, code=OTP_CODE, password=payload.password),
            request=SimpleNamespace(client=None),
            db=db,
        )
        assert result.access_token

    def test_registration_options_exposes_branches(self, client, db):
        world = _make_world(db, requires_branch_level=True)
        response = client.get("/api/academic/registration-options")
        assert response.status_code == 200
        body = response.json()
        assert body["levels"][0]["requires_branch"] is True
        assert any(b["id"] == str(world.branch.id) for b in body["branches"])
        assert body["classes"][0]["branch_id"] == str(world.branch.id)
