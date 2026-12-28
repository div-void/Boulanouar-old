"""Private document storage.

Educational documents live in a private Supabase Storage bucket when
``SUPABASE_URL`` / ``SUPABASE_SERVICE_ROLE_KEY`` are configured. The API talks
to the Storage REST API directly with ``httpx`` (already a dependency), so no
provider SDK is required.

Local development and the hermetic test suite fall back to
``backend/uploads/materials`` when Supabase Storage is not configured. That
fallback is never used in production: the settings validator refuses to start
a production process without Supabase Storage, and the runtime guard below
raises instead of writing documents to an ephemeral container disk.

Security notes:
  * The service-role key never leaves the backend; it is only sent to the
    Supabase Storage API.
  * Objects are only read through the authenticated download route. This
    module never returns a public object URL.
  * Object keys are server-generated UUID filenames and are validated again
    here so a malformed database row can never escape the local directory or
    address another bucket path.
"""

from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

LOCAL_ROOT = Path(__file__).resolve().parents[3] / "uploads" / "materials"
_REQUEST_TIMEOUT_SECONDS = 30.0


class StorageError(RuntimeError):
    """The document store is unavailable or rejected the operation."""


class StorageObjectNotFound(StorageError):
    """The requested object does not exist in the store."""


def _use_local_store() -> bool:
    """Return True only for the development/test filesystem fallback.

    Production must use Supabase Storage. The settings validator already
    blocks a production start without it; this runtime check is defense in
    depth so a later settings mutation can never silently write documents to
    an ephemeral container disk.
    """
    if settings.supabase_storage_configured:
        return False
    if settings.is_production:
        raise StorageError("Supabase Storage is required in production")
    return True


def storage_backend() -> str:
    """Return ``"supabase"`` or ``"local"`` for diagnostics and tests."""
    return "local" if _use_local_store() else "supabase"


def _normalize_key(key: str) -> str:
    """Reject path-like keys; stored filenames are single UUID components."""
    if not key or key in {".", ".."} or "/" in key or "\\" in key or Path(key).name != key:
        raise StorageError("Invalid storage key")
    return key


def _remote_base() -> str:
    return settings.supabase_url.rstrip("/")


def _remote_headers(content_type: str | None = None) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "apikey": settings.supabase_service_role_key,
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _object_url(key: str, *, action: str = "object") -> str:
    bucket = quote(settings.supabase_storage_bucket, safe="")
    return f"{_remote_base()}/storage/v1/{action}/{bucket}/{quote(key, safe='')}"


def save_document(key: str, data: bytes, content_type: str) -> None:
    """Store one document under a server-generated key."""
    key = _normalize_key(key)
    if not _use_local_store():
        try:
            with httpx.Client(timeout=_REQUEST_TIMEOUT_SECONDS) as client:
                response = client.post(
                    _object_url(key),
                    content=data,
                    headers={**_remote_headers(content_type), "x-upsert": "false"},
                )
        except httpx.HTTPError as exc:
            logger.warning("Supabase Storage upload failed: %s", type(exc).__name__)
            raise StorageError("Document storage is unavailable") from exc
        if response.status_code not in (200, 201):
            logger.warning("Supabase Storage upload rejected with status %s", response.status_code)
            raise StorageError("Document storage rejected the upload")
        return

    target = LOCAL_ROOT / key
    try:
        LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except OSError as exc:
        logger.warning("Local document storage failed: %s", type(exc).__name__)
        raise StorageError("Document storage is unavailable") from exc


def read_document(key: str) -> bytes:
    """Read a document for the authenticated download route."""
    key = _normalize_key(key)
    if not _use_local_store():
        try:
            with httpx.Client(timeout=_REQUEST_TIMEOUT_SECONDS) as client:
                response = client.get(_object_url(key), headers=_remote_headers())
        except httpx.HTTPError as exc:
            logger.warning("Supabase Storage download failed: %s", type(exc).__name__)
            raise StorageError("Document storage is unavailable") from exc
        if response.status_code == 404:
            raise StorageObjectNotFound("Document not found")
        if response.status_code != 200:
            logger.warning("Supabase Storage download rejected with status %s", response.status_code)
            raise StorageError("Document storage is unavailable")
        return response.content

    target = LOCAL_ROOT / key
    try:
        return target.read_bytes()
    except FileNotFoundError as exc:
        raise StorageObjectNotFound("Document not found") from exc
    except OSError as exc:
        logger.warning("Local document read failed: %s", type(exc).__name__)
        raise StorageError("Document storage is unavailable") from exc


def delete_document(key: str) -> bool:
    """Delete a document. Missing objects are not an error."""
    key = _normalize_key(key)
    if not _use_local_store():
        try:
            with httpx.Client(timeout=_REQUEST_TIMEOUT_SECONDS) as client:
                response = client.delete(_object_url(key), headers=_remote_headers())
        except httpx.HTTPError as exc:
            logger.warning("Supabase Storage delete failed: %s", type(exc).__name__)
            raise StorageError("Document storage is unavailable") from exc
        if response.status_code == 404:
            return False
        if response.status_code not in (200, 204):
            logger.warning("Supabase Storage delete rejected with status %s", response.status_code)
            raise StorageError("Document storage is unavailable")
        return True

    target = LOCAL_ROOT / key
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.warning("Local document delete failed: %s", type(exc).__name__)
        raise StorageError("Document storage is unavailable") from exc
