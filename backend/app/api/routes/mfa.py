"""Two-factor authentication (TOTP) endpoints.

Designed around the existing auth architecture:

  * Management endpoints (status / setup / verify-setup / disable /
    regenerate recovery codes) are authenticated and always derive the target
    user from the authenticated identity (never from a supplied user id — no
    IDOR).
  * Login-completion endpoints (verify / recovery) consume a short-lived,
    single-purpose challenge token that is only issued after the password
    factor has been verified. A normal access/refresh JWT pair is minted ONLY
    after a valid second factor, never before.

Challenge protection: challenge tokens carry a random jti. A process-local set
tracks consumed jti values and per-challenge attempt counts so a replayed
challenge cannot mint tokens twice and OTP brute force is capped. Combined with
the global rate limiter on /api/auth/2fa/* this provides defence in depth for a
typical single-worker deployment.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.api.services.common import record_audit
from app.api.services import totp as totp_service
from app.core.config import settings
from app.core.security import create_token, verify_password
from app.db.session import get_db
from app.models import User, UserBackupCode
from app.schemas import (
    RecoveryCodesOut,
    TOTPDisableIn,
    TOTPEnableIn,
    TOTPRecoveryLoginIn,
    TOTPSetupOut,
    TOTPStatusOut,
    TOTPVerifyLoginIn,
    TokenPair,
)

router = APIRouter(prefix="/auth/2fa", tags=["2fa"])

# ---------------------------------------------------------------------------
# Process-local challenge state (jti -> {attempts, consumed, exp}).
# Same scope as the in-memory rate limiter: single-worker deployments.
# ---------------------------------------------------------------------------
_challenge_state: dict[str, dict] = {}


def _challenge_cleanup() -> None:
    now = time.monotonic()
    expired = [jti for jti, st in _challenge_state.items() if st.get("exp", 0) < now]
    for jti in expired:
        _challenge_state.pop(jti, None)


def _mark_attempt(jti: str, expiry_secs: int) -> int:
    _challenge_cleanup()
    state = _challenge_state.setdefault(jti, {"attempts": 0, "consumed": False, "exp": time.monotonic() + expiry_secs})
    state["attempts"] += 1
    return state["attempts"]


def _is_consumed(jti: str) -> bool:
    _challenge_cleanup()
    return bool(_challenge_state.get(jti, {}).get("consumed"))


def _consume(jti: str) -> None:
    _challenge_cleanup()
    _challenge_state[jti] = {"attempts": 0, "consumed": True, "exp": time.monotonic() + settings.totp_challenge_ttl_seconds}


def _token_pair(user: User) -> TokenPair:
    from datetime import timedelta

    return TokenPair(
        access_token=create_token(user.id, user.role.name, timedelta(minutes=settings.access_token_expire_minutes)),
        refresh_token=create_token(user.id, user.role.name, timedelta(days=settings.refresh_token_expire_days), refresh=True),
    )


def _decode_challenge_or_401(challenge: str) -> dict:
    try:
        return totp_service.decode_challenge(challenge)
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired 2FA challenge")


def _resolve_challenge_user(db: Session, claims: dict) -> User:
    try:
        user_id = UUID(claims["sub"])
    except (KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid challenge")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid challenge")
    return user


# ---------------------------------------------------------------------------
# Status + management (authenticated)
# ---------------------------------------------------------------------------


@router.get("/status", response_model=TOTPStatusOut)
def twofa_status(user: User = Depends(current_user), db: Session = Depends(get_db)) -> TOTPStatusOut:
    has_codes = (
        db.scalar(select(func.count(UserBackupCode.id)).where(UserBackupCode.user_id == user.id, UserBackupCode.used_at.is_(None))) or 0
    ) > 0
    return TOTPStatusOut(enabled=user.totp_enabled, has_recovery_codes=has_codes, totp_enabled_at=user.totp_enabled_at)


@router.post("/setup", response_model=TOTPSetupOut)
def setup(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> TOTPSetupOut:
    if user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor authentication is already enabled")

    secret = totp_service._generate_secret()
    user.totp_pending_secret_ciphertext = totp_service.encrypt_totp_secret(secret)
    user.totp_pending_secret_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, user, "2fa.setup_started", "user", str(user.id))
    db.commit()

    return TOTPSetupOut(
        provisioning_uri=totp_service.provisioning_uri(secret, user.email),
        secret=secret,
        enabled=False,
    )


@router.post("/setup/verify", response_model=RecoveryCodesOut)
def verify_setup(
    payload: TOTPEnableIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> RecoveryCodesOut:
    if user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor authentication is already enabled")
    if not user.totp_pending_secret_ciphertext:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending 2FA setup")

    # Expire abandoned setups.
    if user.totp_pending_secret_at and datetime.now(timezone.utc) - user.totp_pending_secret_at > timedelta(seconds=settings.totp_challenge_ttl_seconds):
        user.totp_pending_secret_ciphertext = None
        user.totp_pending_secret_at = None
        db.commit()
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="2FA setup expired. Please start again.")

    try:
        secret = totp_service.decrypt_totp_secret(user.totp_pending_secret_ciphertext)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid 2FA setup")

    code = totp_service.normalize_totp_code(payload.code)
    if not totp_service.verify_totp(secret, code):
        record_audit(db, user, "2fa.verify_setup_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid code. Try again.")

    user.totp_enabled = True
    user.totp_enabled_at = datetime.now(timezone.utc)
    user.totp_secret_ciphertext = user.totp_pending_secret_ciphertext
    user.totp_pending_secret_ciphertext = None
    user.totp_pending_secret_at = None
    db.add(user)

    # Generate one-time recovery codes (shown once, hashes stored).
    codes = totp_service.generate_recovery_codes()
    # Invalidate any prior codes (should be none at first enable).
    db.execute(delete(UserBackupCode).where(UserBackupCode.user_id == user.id))
    for code in codes:
        db.add(UserBackupCode(user_id=user.id, code_hash=totp_service.hash_recovery_code(code)))

    record_audit(db, user, "2fa.enabled", "user", str(user.id))
    db.commit()
    return RecoveryCodesOut(codes=codes)


# ---------------------------------------------------------------------------
# Login completion (public, guarded by the short-lived challenge)
# ---------------------------------------------------------------------------


@router.post("/verify", response_model=TokenPair)
def login_verify(
    payload: TOTPVerifyLoginIn,
    db: Session = Depends(get_db),
) -> TokenPair:
    claims = _decode_challenge_or_401(payload.challenge)
    jti = claims.get("jti")
    user = _resolve_challenge_user(db, claims)

    if not user.totp_enabled or not user.totp_secret_ciphertext:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="2FA is not enabled for this account")

    if _is_consumed(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This 2FA challenge has already been used")
    attempts = _mark_attempt(jti, settings.totp_challenge_ttl_seconds)
    if attempts > settings.totp_max_attempts:
        _consume(jti)
        record_audit(db, user, "2fa.login_verify_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many failed attempts. Please sign in again.")

    try:
        secret = totp_service.decrypt_totp_secret(user.totp_secret_ciphertext)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="2FA secret is invalid")
    code = totp_service.normalize_totp_code(payload.code)
    if not totp_service.verify_totp(secret, code):
        record_audit(db, user, "2fa.verify_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid code. Try again.")

    _consume(jti)
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, user, "2fa.login_challenge_completed", "user", str(user.id))
    db.commit()
    return _token_pair(user)


@router.post("/recovery", response_model=TokenPair)
def login_recovery(
    payload: TOTPRecoveryLoginIn,
    db: Session = Depends(get_db),
) -> TokenPair:
    claims = _decode_challenge_or_401(payload.challenge)
    jti = claims.get("jti")
    user = _resolve_challenge_user(db, claims)

    if not user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="2FA is not enabled for this account")

    if _is_consumed(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This 2FA challenge has already been used")
    attempts = _mark_attempt(jti, settings.totp_challenge_ttl_seconds)
    if attempts > settings.totp_max_attempts:
        _consume(jti)
        record_audit(db, user, "2fa.recovery_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many failed attempts. Please sign in again.")

    normalized = totp_service.normalize_totp_code(payload.recovery_code).upper()
    provided_hash = totp_service.hash_recovery_code(normalized)
    # Find a matching unused code owned by this user.
    candidate = db.scalar(
        select(UserBackupCode).where(
            UserBackupCode.user_id == user.id,
            UserBackupCode.code_hash == provided_hash,
            UserBackupCode.used_at.is_(None),
        )
    )
    if candidate is None:
        record_audit(db, user, "2fa.recovery_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid recovery code")

    candidate.used_at = datetime.now(timezone.utc)
    db.add(candidate)
    _consume(jti)
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, user, "2fa.backup_code_used", "user", str(user.id))
    db.commit()
    return _token_pair(user)


# ---------------------------------------------------------------------------
# Recovery-code regeneration (authenticated + strong re-auth)
# ---------------------------------------------------------------------------


@router.post("/recovery-codes", response_model=RecoveryCodesOut)
def regenerate_recovery_codes(
    payload: TOTPDisableIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> RecoveryCodesOut:
    # Requires current password + current TOTP (reuse the disable schema which
    # carries both). Strong re-authentication prevents a stolen-session takeover.
    _require_strong_reauth(db, user, payload, "recovery")
    codes = totp_service.generate_recovery_codes()
    db.execute(delete(UserBackupCode).where(UserBackupCode.user_id == user.id))
    for code in codes:
        db.add(UserBackupCode(user_id=user.id, code_hash=totp_service.hash_recovery_code(code)))
    record_audit(db, user, "2fa.recovery_codes_regenerated", "user", str(user.id))
    db.commit()
    return RecoveryCodesOut(codes=codes)


# ---------------------------------------------------------------------------
# Disable (authenticated + strong re-auth)
# ---------------------------------------------------------------------------


@router.post("/disable", response_model=dict)
def disable(
    payload: TOTPDisableIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_strong_reauth(db, user, payload, "disable")
    user.totp_enabled = False
    user.totp_secret_ciphertext = None
    user.totp_pending_secret_ciphertext = None
    user.totp_pending_secret_at = None
    user.totp_enabled_at = None
    db.add(user)
    db.execute(delete(UserBackupCode).where(UserBackupCode.user_id == user.id))
    record_audit(db, user, "2fa.disabled", "user", str(user.id))
    db.commit()
    return {"status": "ok"}


def _require_strong_reauth(db: Session, user: User, payload: TOTPDisableIn, action: str) -> None:
    """Password + current TOTP are both required to disable 2FA or regenerate
    recovery codes — a random authenticated browser session cannot do it with
    one click."""
    if not user.totp_enabled or not user.totp_secret_ciphertext:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="2FA is not enabled")
    # Password factor.
    if not verify_password(payload.password, user.password_hash):
        record_audit(db, user, f"2fa.{action}_auth_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Current password is incorrect")
    # TOTP factor.
    try:
        secret = totp_service.decrypt_totp_secret(user.totp_secret_ciphertext)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="2FA state is invalid")
    code = totp_service.normalize_totp_code(payload.code)
    if not totp_service.verify_totp(secret, code):
        record_audit(db, user, f"2fa.{action}_auth_failed", "user", str(user.id))
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid authenticator code")
