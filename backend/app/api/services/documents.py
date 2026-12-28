"""Validation and storage for teacher/admin educational documents.

The upload chain mirrors the media module: extension allow-list, MIME
allow-list, magic-byte content check, size cap, and a server-generated UUID
storage name. Client filenames never reach the filesystem or object store.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.api.services import storage
from app.core.config import settings

# Documents allowed for educational materials: (extension, MIME).
ALLOWED_DOCUMENTS = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".zip": "application/zip",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

MAX_FILE_BYTES = settings.max_upload_mb * 1024 * 1024


@dataclass(frozen=True)
class StoredDocument:
    filename: str
    mime_type: str
    size_bytes: int


def _sniff_document(head: bytes) -> str | None:
    """Magic-byte signatures for the document allow-list."""
    if head.startswith(b"%PDF-"):
        return ".pdf"
    if head[:4] == b"\xd0\xcf\x11\xe0":  # legacy MS Office (doc/xls/ppt)
        return ".doc"
    if head[:2] == b"PK" and head[2:4] == b"\x03\x04":  # zip container (docx/xlsx/pptx)
        return ".docx"
    if head.startswith(b"PK\x05\x06") or head.startswith(b"PK\x07\x08"):
        return ".zip"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if _looks_like_text(head):
        return ".txt"
    return None


def _looks_like_text(head: bytes) -> bool:
    """Plain text has no magic bytes: accept only if every byte is printable
    ASCII, a common whitespace, or a UTF-8 byte — and the sample is not
    empty. Binary payloads (executables, renames) contain NUL/control/DEL
    bytes and are rejected."""
    if not head:
        return False
    for byte in head:
        if byte == 0:  # NUL is the standard text/binary discriminator
            return False
        if byte < 0x20 and byte not in (0x09, 0x0A, 0x0D):  # tab/LF/CR only
            return False
        if byte == 0x7F:  # DEL never appears in legitimate plain text
            return False
    return True


def store_document(file: UploadFile, *, max_bytes: int | None = None) -> StoredDocument:
    """Validate an uploaded file and write it to the private document store."""
    limit = max_bytes if max_bytes is not None else MAX_FILE_BYTES

    declared_ext = Path(file.filename or "").suffix.lower()
    if declared_ext not in ALLOWED_DOCUMENTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_DOCUMENTS))}",
        )
    if file.content_type and file.content_type not in ALLOWED_DOCUMENTS.values():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported content type")

    payload_bytes = file.file.read(limit + 1)
    if len(payload_bytes) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_mb} MB limit",
        )
    if not payload_bytes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Empty file")

    sniffed = _sniff_document(payload_bytes)
    if sniffed is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File content does not match an allowed document type",
        )
    # Content must agree with the declared extension (zip-family and legacy
    # Office formats collapse to their family signature).
    sniff_family = {".doc": (".doc", ".xls", ".ppt"), ".docx": (".docx", ".xlsx", ".pptx", ".zip")}.get(sniffed, (sniffed,))
    if declared_ext not in sniff_family:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File content does not match the declared file type",
        )

    safe_name = f"{uuid.uuid4().hex}{declared_ext}"
    try:
        storage.save_document(safe_name, payload_bytes, ALLOWED_DOCUMENTS[declared_ext])
    except storage.StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage is unavailable",
        ) from exc
    return StoredDocument(
        filename=safe_name,
        mime_type=ALLOWED_DOCUMENTS[declared_ext],
        size_bytes=len(payload_bytes),
    )
