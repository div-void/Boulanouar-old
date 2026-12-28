"""Media library management + secure image upload.

Upload security:
  - Size enforced from MAX_UPLOAD_MB (server-side, streamed).
  - Extension allow-list AND MIME allow-list AND magic-byte signature check
    (a renamed executable can never pass all three).
  - Filenames are server-generated UUIDs — client filenames are never used
    for storage, so path traversal and unsafe names are structurally impossible.
  - Images are re-encoded where Pillow is available; otherwise stored raw
    under the validated extension. Stored files are served from /uploads.

RBAC: only SUPER_ADMIN and ADMIN (managers) may upload or edit metadata.
The public gallery reads published media through /api/public.py.
"""

import uuid
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services.common import record_audit
from app.core.config import settings
from app.db.session import get_db
from app.models import MediaFile, RoleName, User

router = APIRouter(prefix="/media", tags=["media"])

MEDIA_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN)

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads" / "media"
MAX_FILE_BYTES = settings.max_upload_mb * 1024 * 1024

# (extension, MIME) allow-list — images only.
ALLOWED_IMAGES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

# Magic-byte signatures for the allow-list.
def _sniff_extension(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return None


def _process_image(payload: bytes) -> tuple[bytes, str]:
    """Re-encode an uploaded image into a safe web-friendly format.

    Returns (bytes, extension). Converts to WebP (quality 85) when Pillow is
    available and the image processes cleanly; otherwise returns the original
    validated bytes under a compatible extension as a fallback. Oversized
    images are rejected rather than stored.
    """
    try:
        import io

        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(payload)) as img:
            img = ImageOps.exif_transpose(img)
            width, height = img.size
            if width > settings.max_image_dimension or height > settings.max_image_dimension:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Image dimensions exceed the {settings.max_image_dimension}px limit",
                )
            if img.mode not in ("RGB", "RGBA", "L"):
                img = img.convert("RGB")
            buffer = io.BytesIO()
            img.save(buffer, format="WEBP", quality=85, method=6)
            return buffer.getvalue(), ".webp"
    except HTTPException:
        raise
    except Exception:
        # Pillow unavailable or image could not be processed — fall back to the
        # validated raw bytes under a compatible extension.
        sniffed = _sniff_extension(payload[:12])
        return payload, sniffed or ".img"


class MediaMetaIn(BaseModel):
    category: str = Field(min_length=2, max_length=80)
    caption_en: str | None = Field(default=None, max_length=255)
    caption_ar: str | None = Field(default=None, max_length=255)
    alt_en: str | None = Field(default=None, max_length=255)
    alt_ar: str | None = Field(default=None, max_length=255)
    is_hero: bool = False
    is_featured: bool = False


@router.get("/manage", response_model=list[dict])
def list_media(
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(MediaFile).order_by(MediaFile.created_at.desc()).limit(200)).all()
    return [
        {
            "id": str(row.id),
            "url": row.url,
            "filename": row.filename,
            "category": row.category,
            "caption_en": row.caption_en,
            "caption_ar": row.caption_ar,
            "is_hero": row.is_hero,
            "is_featured": row.is_featured,
            "published": row.deleted_at is None,
        }
        for row in rows
    ]


@router.post("/upload", response_model=dict, status_code=status.HTTP_201_CREATED)
def upload_image(
    file: UploadFile,
    category: str = "Gallery",
    caption_en: str | None = None,
    caption_ar: str | None = None,
    alt_en: str | None = None,
    alt_ar: str | None = None,
    is_hero: bool = False,
    is_featured: bool = False,
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    # 1. Validate declared filename extension against the allow-list.
    declared_name = file.filename or ""
    ext = Path(declared_name).suffix.lower()
    if ext not in ALLOWED_IMAGES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_IMAGES))}")

    # 2. Validate the declared MIME type.
    if file.content_type and file.content_type not in ALLOWED_IMAGES.values():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported content type")

    # 3. Read with size cap, then verify the actual bytes (magic numbers).
    payload = file.file.read(MAX_FILE_BYTES + 1)
    if len(payload) > MAX_FILE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=f"File exceeds the {settings.max_upload_mb} MB limit")
    if not payload:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Empty file")
    sniffed = _sniff_extension(payload)
    if sniffed is None or (sniffed == ".jpg" and ext not in (".jpg", ".jpeg")) or (sniffed != ".jpg" and sniffed != ext):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="File content does not match an allowed image type")

    # 4. Re-encode to a safe web-friendly format (WebP) with Pillow. This
    #    normalizes the bytes (no embedded active content), enforces dimension
    #    limits, and produces a consistently optimized file. If Pillow is
    #    unavailable or the image cannot be processed, the validated raw bytes
    #    are stored under the sniffed extension as a compatible fallback.
    stored_bytes, stored_ext = _process_image(payload)

    # 5. Server-generated filename — client names are never used for storage.
    safe_name = f"{uuid.uuid4().hex}{stored_ext}"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / safe_name
    destination.write_bytes(stored_bytes)

    row = MediaFile(
        url=f"/uploads/media/{safe_name}",
        filename=safe_name,
        category=category,
        caption_en=caption_en,
        caption_ar=caption_ar,
        alt_en=alt_en or caption_en or "Institution image",
        alt_ar=alt_ar or caption_ar or "صورة المؤسسة",
        is_hero=is_hero,
        is_featured=is_featured,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor, "media.uploaded", "media", str(row.id))
    db.commit()
    return {"id": str(row.id), "url": row.url, "category": row.category}


@router.patch("/{media_id}/meta", response_model=dict)
def update_meta(
    media_id: UUID,
    payload: MediaMetaIn,
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(MediaFile, media_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    row.category = payload.category
    row.caption_en = payload.caption_en
    row.caption_ar = payload.caption_ar
    row.alt_en = payload.alt_en or payload.caption_en or row.alt_en
    row.alt_ar = payload.alt_ar or payload.caption_ar or row.alt_ar
    row.is_hero = payload.is_hero
    row.is_featured = payload.is_featured
    db.add(row)
    record_audit(db, actor, "media.meta_updated", "media", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": "ok"}


@router.post("/{media_id}/unpublish", response_model=dict)
def unpublish(
    media_id: UUID,
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    """Soft-delete: hidden from every public listing, restorable."""
    row = db.get(MediaFile, media_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    from datetime import datetime, timezone

    row.deleted_at = datetime.now(timezone.utc)
    db.add(row)
    record_audit(db, actor, "media.unpublished", "media", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": "unpublished"}


@router.post("/{media_id}/publish", response_model=dict)
def publish(
    media_id: UUID,
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(MediaFile, media_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    row.deleted_at = None
    db.add(row)
    record_audit(db, actor, "media.published", "media", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": "published"}


@router.delete("/{media_id}")
def delete_media(
    media_id: UUID,
    actor: User = Depends(require_roles(*MEDIA_ROLES)),
    db: Session = Depends(get_db),
):
    row = db.get(MediaFile, media_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    record_audit(db, actor, "media.deleted", "media", str(row.id))
    # Remove the stored file best-effort; the DB row is deleted.
    try:
        stored = UPLOAD_DIR / row.filename
        if stored.is_file() and stored.parent == UPLOAD_DIR:
            stored.unlink()
    except OSError:
        pass
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}
