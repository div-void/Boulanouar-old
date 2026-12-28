from datetime import datetime, timedelta, timezone
from uuid import UUID

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def create_token(user_id: UUID, role: str, expires_delta: timedelta, refresh: bool = False) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "role": role, "iat": now, "exp": now + expires_delta, "typ": "refresh" if refresh else "access"}
    key = settings.refresh_secret_key if refresh else settings.secret_key
    return jwt.encode(payload, key, algorithm=ALGORITHM)


def decode_token(token: str, expected_type: str = "access") -> dict:
    """Decode and validate a JWT of the expected type ("access" or "refresh").

    Raises jwt.JWTError when the token is invalid, expired or has the wrong type.
    """
    key = settings.refresh_secret_key if expected_type == "refresh" else settings.secret_key
    payload = jwt.decode(token, key, algorithms=[ALGORITHM])
    if payload.get("typ") != expected_type:
        raise JWTError("Invalid token type")
    return payload


# ---------------------------------------------------------------------------
# TOTP secret protection (AEAD, derived from the platform SECRET_KEY).
# ---------------------------------------------------------------------------
# The `cryptography` package (AESGCM) is already a dependency through
# python-jose[cryptography]; we reuse it here so no new runtime package is
# needed to protect TOTP secrets at rest. A key is derived from the platform
# secret each process so stored values stay tied to SECRET_KEY.

_TOKEN_TAG = b"hbi-totp-v1"


def _totp_secret_key() -> bytes:
    import hashlib

    return hashlib.sha256(settings.secret_key.encode("utf-8")).digest()


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a TOTP secret (or any small string) for storage at rest.

    Returns a tagged, base64-encoded token. The same encryption key is derived
    from settings.secret_key, so rotating SECRET_KEY invalidates stored secrets
    (users would re-enable 2FA).
    """
    import base64
    import os

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    cipher = AESGCM(_totp_secret_key())
    ct = cipher.encrypt(nonce, plaintext.encode("utf-8"), _TOKEN_TAG)
    return base64.urlsafe_b64encode(_TOKEN_TAG + nonce + ct).decode("ascii")


def decrypt_secret(token: str) -> str:
    """Decrypt a value produced by encrypt_secret(). Raises ValueError if it is
    malformed, has the wrong tag, or cannot be verified (including after a
    SECRET_KEY rotation)."""
    import base64

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    if not raw.startswith(_TOKEN_TAG) or len(raw) < len(_TOKEN_TAG) + 12 + 16:
        raise ValueError("malformed secret token")
    nonce = raw[len(_TOKEN_TAG):len(_TOKEN_TAG) + 12]
    ct = raw[len(_TOKEN_TAG) + 12:]
    cipher = AESGCM(_totp_secret_key())
    return cipher.decrypt(nonce, ct, _TOKEN_TAG).decode("utf-8")
