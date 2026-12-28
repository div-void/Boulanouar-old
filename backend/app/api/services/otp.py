"""Email one-time-password (OTP) challenges.

The backend is the single authority for OTP policy; frontend countdowns are
a usability feature only.

Policy (all limits come from settings — see app/core/config.py):
  * TTL:            `otp_ttl_seconds` (default 5 minutes) from issuance.
  * Resend cooldown:`otp_resend_cooldown_seconds` (default 60s) between two
                    requests for the same email + purpose.
  * Issuance limit: `otp_max_issuance_requests` (default 5) per email + purpose
                    inside the rolling `otp_issuance_window_seconds` (default
                    1 hour). The window slides — requesting a new code never
                    resets the counter.
  * Verify attempts:`otp_max_verify_attempts` (default 5) incorrect tries
                    before the OTP is invalidated.
  * Single use:     successful verification stamps consumed_at; resending
                    revokes the previous active challenge for that
                    email + purpose. Expired, consumed, revoked or
                    invalidated codes are always rejected.

Codes are 6-digit, generated with `secrets` (CSPRNG) and stored only as a
keyed HMAC-SHA256 digest (HMAC key = platform SECRET_KEY). Challenges
persist in PostgreSQL so limits hold across multiple workers.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import OtpChallenge

# In-process serialization for OTP issuance and verification. This complements
# the database-level guarantees (PostgreSQL advisory lock / SELECT ... FOR
# UPDATE row lock) so check-then-act sequences are atomic even for workers
# that share one process. OTP endpoints are rate-limited, so a module-level
# lock adds negligible contention.
_ISSUANCE_LOCK = threading.Lock()
_VERIFICATION_LOCK = threading.Lock()

# ---------------------------------------------------------------------------
# Purposes — a code issued for one purpose can never authorize another.
# ---------------------------------------------------------------------------
PURPOSE_REGISTRATION = "registration"
PURPOSE_STAFF_ONBOARDING = "staff_onboarding"
PURPOSE_STUDENT_ONBOARDING = "student_onboarding"
PURPOSE_PASSWORD_RESET = "password_reset"
PURPOSE_EMAIL_CHANGE = "email_change"

ALL_PURPOSES = frozenset(
    {
        PURPOSE_REGISTRATION,
        PURPOSE_STAFF_ONBOARDING,
        PURPOSE_STUDENT_ONBOARDING,
        PURPOSE_PASSWORD_RESET,
        PURPOSE_EMAIL_CHANGE,
    }
)

# Purposes the public may request directly (self-service flows). Staff and
# student onboarding codes are only issued by authorized backend flows.
PUBLIC_PURPOSES = frozenset({PURPOSE_PASSWORD_RESET})


class OtpError(Exception):
    """Safe OTP failure. `reason` is a stable, non-sensitive code the frontend
    maps to a localized message; it never contains the expected code, the
    email, or provider details."""

    def __init__(self, reason: str, status_code: int = 400, retry_after: int | None = None) -> None:
        self.reason = reason
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(reason)


def generate_code(length: int = 6) -> str:
    """Cryptographically secure numeric OTP (CSPRNG, never modulo bias)."""
    return "".join(secrets.choice("0123456789") for _ in range(length))


def hash_code(code: str) -> str:
    """Keyed HMAC-SHA256 digest of the code — never stored or logged raw."""
    return hmac.new(settings.secret_key.encode("utf-8"), code.encode("utf-8"), hashlib.sha256).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; pin them to UTC so comparisons never
    raise (same defensive pattern as the invitation service)."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def issue_otp(db: Session, *, email: str, purpose: str, ip_address: str | None = None) -> tuple[OtpChallenge, str]:
    """Issue a new OTP for (email, purpose).

    Enforces, atomically with respect to the caller's transaction:
      * purpose must be known;
      * the rolling issuance limit (5 per window per email + purpose);
      * the resend cooldown (60s between requests for the same email+purpose);
      * invalidation of the previous active challenge (resend replaces).

    Returns (challenge, plaintext_code). The plaintext is returned exactly
    once — the caller must deliver it via the email service. It is never
    stored, logged, serialized, or included in any API response.
    """
    if purpose not in ALL_PURPOSES:
        raise OtpError("invalid_purpose", status_code=422)

    email = email.strip().lower()
    now = _now()

    # Serialize issuance for (email, purpose) on PostgreSQL so concurrent
    # requests cannot both pass the rolling-limit check and overshoot it.
    # Advisory transaction locks are released automatically at commit/rollback.
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text

        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"otp-issue:{purpose}:{email}"})

    with _ISSUANCE_LOCK:
        return _issue_otp_locked(db, email=email, purpose=purpose, ip_address=ip_address, now=now)


def _issue_otp_locked(db: Session, *, email: str, purpose: str, ip_address: str | None, now: datetime) -> tuple[OtpChallenge, str]:
    window_start = now - timedelta(seconds=settings.otp_issuance_window_seconds)

    recent_count = db.scalar(
        select(func.count(OtpChallenge.id)).where(
            OtpChallenge.email == email,
            OtpChallenge.purpose == purpose,
            OtpChallenge.created_at > window_start,
        )
    )
    if recent_count is None:
        recent_count = 0
    if recent_count >= settings.otp_max_issuance_requests:
        raise OtpError("limit_reached", status_code=429)

    latest = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.email == email, OtpChallenge.purpose == purpose)
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )
    if latest is not None:
        issued_at = _parse_dt(latest.created_at) or now
        elapsed = (now - issued_at).total_seconds()
        if elapsed < settings.otp_resend_cooldown_seconds:
            raise OtpError(
                "cooldown",
                status_code=429,
                retry_after=max(1, int(settings.otp_resend_cooldown_seconds - elapsed) + 1),
            )
        # Resend invalidates the previous active challenge for this pair.
        if latest.revoked_at is None and latest.consumed_at is None:
            latest.revoked_at = now
            db.add(latest)

    code = generate_code()
    challenge = OtpChallenge(
        purpose=purpose,
        email=email,
        code_hash=hash_code(code),
        expires_at=now + timedelta(seconds=settings.otp_ttl_seconds),
        attempts=0,
        consumed_at=None,
        revoked_at=None,
        ip_address=ip_address,
    )
    db.add(challenge)
    db.flush()
    return challenge, code


def verify_otp(db: Session, *, email: str, purpose: str, code: str) -> OtpChallenge:
    """Verify a code against the latest active challenge for (email, purpose).

    The challenge row is locked (SELECT ... FOR UPDATE on PostgreSQL) so
    concurrent verification attempts cannot bypass the attempt cap or consume
    the same code twice. On success the challenge is consumed atomically.

    Raises OtpError with a safe reason for: no challenge, replaced, expired,
    consumed (already used), too many attempts, or an invalid code.
    """
    if purpose not in ALL_PURPOSES:
        raise OtpError("invalid_purpose", status_code=422)

    email = email.strip().lower()
    now = _now()

    with _VERIFICATION_LOCK:
        return _verify_otp_locked(db, email=email, purpose=purpose, code=code.strip(), now=now)


def _verify_otp_locked(db: Session, *, email: str, purpose: str, code: str, now: datetime) -> OtpChallenge:
    challenge = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.email == email, OtpChallenge.purpose == purpose)
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if challenge is None:
        raise OtpError("invalid")
    if challenge.consumed_at is not None:
        raise OtpError("used", status_code=410)
    if challenge.revoked_at is not None:
        # Replaced by a newer code for the same email + purpose.
        raise OtpError("used", status_code=410)

    expires_at = _parse_dt(challenge.expires_at)
    if expires_at is not None and expires_at <= now:
        # Invalidate the expired challenge so it can never become usable.
        challenge.revoked_at = now
        db.add(challenge)
        raise OtpError("expired", status_code=410)

    if challenge.attempts >= settings.otp_max_verify_attempts:
        challenge.revoked_at = now
        db.add(challenge)
        raise OtpError("too_many_attempts", status_code=429)

    challenge.attempts = (challenge.attempts or 0) + 1
    if not hmac.compare_digest(challenge.code_hash, hash_code(code.strip())):
        if challenge.attempts >= settings.otp_max_verify_attempts:
            # Fifth (or later) wrong code: invalidate the OTP itself.
            challenge.revoked_at = now
        db.add(challenge)
        raise OtpError("invalid")

    challenge.consumed_at = now
    db.add(challenge)
    return challenge


def cleanup_expired_otps(db: Session, *, retention_seconds: int = 30 * 24 * 3600) -> int:
    """Delete expired challenges older than the retention period.

    Only expired rows are removed — active, recently consumed and unrelated
    challenges are never touched. Called opportunistically by issuance so
    the table never grows without bound.
    """
    cutoff = _now() - timedelta(seconds=retention_seconds)
    expired_ids = db.scalars(
        select(OtpChallenge.id).where(
            OtpChallenge.expires_at < cutoff,
            OtpChallenge.consumed_at.is_not(None) | OtpChallenge.revoked_at.is_not(None),
        )
    ).all()
    if not expired_ids:
        return 0
    db.query(OtpChallenge).filter(OtpChallenge.id.in_(expired_ids)).delete(synchronize_session=False)
    return len(expired_ids)
