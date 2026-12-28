from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import lists as list_service
from app.api.services import overview as overview_service
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import RegistrationRequest, RoleName, User

router = APIRouter(prefix="/admin", tags=["admin"])

ADMIN_ROLES = [RoleName.SUPER_ADMIN, RoleName.ADMIN]
# Platform-wide administrative endpoints. The backend ADMIN role is the
# Institution Director / Manager (frontend "MANAGER") and must only manage
# its own institution through /api/manager/*. Listing every platform user,
# every director, every institution, the full audit trail and the
# cross-institution platform dashboard are exclusively SUPER_ADMIN concerns.
# The frontend already gates these behind GENERAL_ADMIN; this is the
# server-side enforcement so a manager cannot reach them by direct API call.
PLATFORM_ADMIN_ROLES = [RoleName.SUPER_ADMIN]


@router.get("/dashboard")
def dashboard(
    current_user: User = Depends(require_roles(*PLATFORM_ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return overview_service.admin_overview(db)


@router.get("/institutions")
def institutions(
    current_user: User = Depends(require_roles(*PLATFORM_ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.institutions_list(db)


@router.get("/users")
def users(
    current_user: User = Depends(require_roles(*PLATFORM_ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.users_list(db)


@router.get("/managers")
def managers(
    current_user: User = Depends(require_roles(*PLATFORM_ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.users_list(db, RoleName.ADMIN.value)


@router.get("/students")
def students(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.students_list(db)


@router.get("/teachers")
def teachers(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.teachers_list(db)


@router.get("/classes")
def classes(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.classes_list(db)


@router.get("/subjects")
def subjects(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.subjects_list(db)


@router.get("/classrooms")
def classrooms(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.classrooms_list(db)


@router.get("/facilities")
def facilities(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.facilities_list(db)


@router.get("/events")
def events(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.events_list(db)


@router.get("/news")
def news(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.news_list(db)


@router.get("/announcements")
def announcements(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.announcements_list(db)


@router.get("/activities")
def activities(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.activities_list(db)


@router.get("/activities/{slug}")
def activities_by_slug(
    slug: str,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.activities_list(db, slug)


@router.get("/audit")
def audit(
    current_user: User = Depends(require_roles(*PLATFORM_ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    return list_service.audit_list(db)


@router.get("/registration-requests")
def registration_requests(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(RegistrationRequest).order_by(RegistrationRequest.created_at.desc()).limit(200)).all()
    return [
        {
            "id": str(row.id),
            "student_full_name": row.student_full_name,
            "date_of_birth": row.date_of_birth.isoformat(),
            "parent_full_name": row.parent_full_name,
            "desired_level": row.desired_level,
            "previous_school": row.previous_school,
            "phone": row.phone,
            "email": row.email,
            "address": row.address,
            "status": row.status,
            "created_at": row.created_at.date().isoformat() if row.created_at else "",
        }
        for row in rows
    ]


@router.post("/registration-requests/{request_id}/status")
def update_registration_request_status(
    request_id: UUID,
    payload: dict,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
):
    new_status = payload.get("status")
    if new_status not in ("accepted", "rejected", "pending"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="status must be accepted, rejected or pending")
    row = db.get(RegistrationRequest, request_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration request not found")
    row.status = new_status
    db.add(row)
    record_audit(db, actor, f"registration_request.{new_status}", "registration_request", str(row.id))
    db.commit()
    return {"id": str(row.id), "status": row.status}
