"""TOTP two-factor authentication helpers.

Concentrates the RFC 6238 / RFC 4226 logic (via the mature `pyotp` package),
one-time backup codes, and the short-lived 2FA login challenge used to defer
normal JWT issuance until the second factor is proven.

Design constraints honored:
  * TOTP verification is delegated to pyotp — no custom cryptography.
  * Clock-skew tolerance of +/- N windows is applied by checking the codes
    of the current and neighbouring time steps.
  * Secrets are stored only as AEAD ciphertext (core/security.encrypt_secret).
  * Backup codes are stored as SHA-256 hashes only, each single-use.
  * A 2FA challenge is a short-lived JWT carrying type=2fa. It is NOT an
    access token and grants no normal API access (the router that consumes it
    only issues a real token pair after a verified TOTP/recovery code).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pyotp

from app.core.config import settings
from app.core.security import create_token, decrypt_secret, encrypt_secret

CHALLENGE_TYPE = "2fa"


# ---------------------------------------------------------------------------
# Secret + provisioning URI
# ---------------------------------------------------------------------------


def _generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, account: str) -> str:
    """otpauth:// URI for authenticator apps (Google/Microsoft/Aegis/...)."""
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=settings.totp_issuer)


# ---------------------------------------------------------------------------
# TOTP verification with the configured clock-skew tolerance
# ---------------------------------------------------------------------------


def _candidate_codes(secret: str) -> set[str]:
    """Codes valid for the current window and +/- skew windows. Computing the
    neighbouring windows (not accepting any arbitrary old code) bounds how far
    a code can be replayed and bounds clock drift.

    Uses epoch seconds (time.time()) so the values exactly match what pyotp's
    TOTP.now() produces (timezone-aware datetimes are mis-handled by pyotp 2.0.1
    in at())."""
    import time as _time

    now = _time.time()
    codes: set[str] = set()
    for offset in range(-settings.totp_skew_steps, settings.totp_skew_steps + 1):
        codes.add(pyotp.TOTP(secret).at(now - 30 * offset))
    return codes


def verify_totp(secret: str, code: str) -> bool:
    """Constant-safe compare of the submitted code against the valid-window set."""
    if not code or not code.isdigit() or len(code) != settings.totp_code_length:
        return False
    expected = _candidate_codes(secret)
    for candidate in expected:
        if hmac.compare_digest(candidate, code):
            return True
    return False


def normalize_totp_code(raw: str) -> str:
    """Strip whitespace/hyphens so pasted codes verify cleanly."""
    return (raw or "").strip().replace(" ", "").replace("-", "")


# ---------------------------------------------------------------------------
# Encrypted-at-rest helpers
# ---------------------------------------------------------------------------


def encrypt_totp_secret(secret: str) -> str:
    return encrypt_secret(secret)


def decrypt_totp_secret(ciphertext: str | None) -> str:
    if not ciphertext:
        raise ValueError("no totp secret stored")
    return decrypt_secret(ciphertext)


# ---------------------------------------------------------------------------
# One-time recovery codes
# ---------------------------------------------------------------------------


def generate_recovery_codes(count: int | None = None) -> list[str]:
    """Return plaintext recovery codes (shown exactly once)."""
    count = count or settings.totp_recovery_code_count
    generated: list[str] = []
    seen: set[str] = set()
    while len(generated) < count:
        # 8 groups of 4 = 16 chars with a hyphen for readability; ~104 bits.
        code = "-".join(secrets.token_hex(2) for _ in range(4)).upper()
        if code in seen:
            continue
        seen.add(code)
        generated.append(code)
    return generated


def hash_recovery_code(code: str) -> str:
    # Normalize consistently (strip, remove separators, uppercase) so that
    # whether the user types "ABC1-DEF2-0000" or "abc1def20000" the hashed
    # value is the same as the one stored during generation.
    normalized = code.strip().replace("-", "").replace(" ", "").upper()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_recovery_code(plain: str, stored_hash: str) -> bool:
    provided = hash_recovery_code(plain)
    return hmac.compare_digest(provided, stored_hash)


# ---------------------------------------------------------------------------
# Short-lived 2FA login challenge (JWT)
# ---------------------------------------------------------------------------


def issue_challenge(user_id: UUID, role: str, email: str) -> str:
    """Issue a short-lived single-purpose token used only to complete login 2FA.

    Carries type=2fa (never access/refresh), a purpose claim binding it to the
    login flow, and a short expiry. It grants no API access on its own.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "typ": CHALLENGE_TYPE,
        "purpose": "login-2fa",
        "jti": secrets.token_urlsafe(16),
        "iat": now,
        "exp": now + timedelta(seconds=settings.totp_challenge_ttl_seconds),
    }
    return create_challenge_token(payload)


def create_challenge_token(payload: dict) -> str:
    """Encode a 2FA challenge token with the platform secret (distinct JWT type)."""
    from jose import jwt

    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_challenge(token: str) -> dict:
    """Decode and validate a 2FA challenge token.

    Raises jwt.JWTError for invalid/expired/wrong-type tokens."""
    from jose import JWTError, jwt

    payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if payload.get("typ") != CHALLENGE_TYPE or payload.get("purpose") != "login-2fa":
        raise JWTError("Invalid challenge")
    return payload
