"""Authenticated downloads for private educational documents.

Documents are never served from a public static directory or a public bucket
URL. Every read passes through this route, which re-checks the caller's role
and the material's academic visibility before streaming the bytes.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.api.services import academic as academic_service
from app.api.services import storage as storage_service
from app.db.session import get_db
from app.models import EducationalResource, User

router = APIRouter(prefix="/materials", tags=["materials"])


@router.get("/{material_id}/download")
def download_material(
    material_id: UUID,
    actor: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Stream a private file after the normal academic visibility checks.

    Missing rows, link-only materials and rows the caller cannot see all
    answer 404 so the endpoint never discloses the existence of another
    class's or teacher's document.
    """
    row = db.get(EducationalResource, material_id)
    if not row or not row.filename or not academic_service.can_access_material(db, actor, row):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    try:
        payload = storage_service.read_document(row.filename)
    except storage_service.StorageObjectNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found") from exc
    except storage_service.StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage is unavailable",
        ) from exc

    return Response(
        content=payload,
        media_type=row.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{row.filename}"',
            "Cache-Control": "private, no-store",
        },
    )
