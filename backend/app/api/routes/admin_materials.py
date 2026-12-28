"""Administrative management of the private educational document library.

The ADMIN (Institution Director / Manager) and SUPER_ADMIN roles can list,
upload and delete any educational document. Teachers use the separate
``/api/teacher/materials`` workspace, which is scoped to their own rows and
assigned classes. Students and plain users have no upload route at all.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import academic as academic_service
from app.api.services import documents as document_service
from app.api.services import storage as storage_service
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import Class, EducationalResource, RoleName, Subject, User

router = APIRouter(prefix="/admin/materials", tags=["admin-materials"])

ADMIN_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN)
MATERIAL_TYPES = ("homework", "assignment", "exam", "test", "revision", "material")


@router.get("")
def list_materials(
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Every non-deleted educational material, including teacher-owned rows."""
    rows = db.scalars(
        select(EducationalResource)
        .where(EducationalResource.deleted_at.is_(None))
        .order_by(EducationalResource.created_at.desc())
        .limit(500)
    ).all()
    return [academic_service.serialize_material_for_staff(row) for row in rows]


@router.post("/upload", status_code=status.HTTP_201_CREATED)
def upload_material(
    file: UploadFile,
    title: str = Form(...),
    material_type: str = Form(...),
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
    description: str | None = Form(None),
    subject_id: UUID | None = Form(None),
    academic_level: str | None = Form(None),
    term: str | None = Form(None),
    due_at: datetime | None = Form(None),
    is_published: bool = Form(False),
    target_class_id: UUID | None = Form(None),
    is_public: bool = Form(False),
) -> dict:
    """Upload a private document as an administrator.

    The same validation and private-storage path as the teacher upload is
    used; administrators are not restricted to assigned classes.
    """
    if material_type not in MATERIAL_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"material_type must be one of: {', '.join(MATERIAL_TYPES)}",
        )
    if len(title.strip()) < 2 or len(title.strip()) > 180:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="title must be 2-180 characters")
    if subject_id and not db.get(Subject, subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    if target_class_id and not db.get(Class, target_class_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target class not found")

    stored = document_service.store_document(file)

    row = EducationalResource(
        title=title.strip(),
        description=description,
        type=material_type,
        url=None,
        subject_id=subject_id,
        academic_level=academic_level,
        term=term,
        due_at=due_at,
        published_at=datetime.now(timezone.utc) if is_published else None,
        created_by_id=actor.id,
        filename=stored.filename,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        target_class_id=target_class_id,
        is_public=is_public,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor, "admin.material_uploaded", "educational_resource", str(row.id))
    db.commit()
    return academic_service.serialize_material_for_staff(row)


@router.delete("/{material_id}")
def delete_material(
    material_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Delete any material and its private stored object."""
    row = db.get(EducationalResource, material_id)
    if not row or row.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material not found")

    record_audit(db, actor, "admin.material_deleted", "educational_resource", str(row.id))
    if row.filename:
        try:
            storage_service.delete_document(row.filename)
        except storage_service.StorageError:
            # Keep the metadata deletion successful even if the object store
            # is temporarily unreachable; the orphan can be cleaned up later.
            pass
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}
