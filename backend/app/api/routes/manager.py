from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import lists as list_service
from app.api.services import overview as overview_service
from app.db.session import get_db
from app.models import RoleName, User

# The Institution Director / Manager maps to the ADMIN backend role. Scope is the
# manager's own institution: this deployment hosts a single institution, so all
# institution data is already isolated from other tenants by design.
# SUPER_ADMIN retains access to every manager route, mirroring the dashboard
# and the admin equivalents.
router = APIRouter(prefix="/manager", tags=["manager"])

MANAGER_ROLES = (RoleName.ADMIN, RoleName.SUPER_ADMIN)


@router.get("/dashboard")
def dashboard(
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
    db: Session = Depends(get_db),
):
    return overview_service.manager_overview(db)


@router.get("/students")
def students(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.students_list(db)


@router.get("/teachers")
def teachers(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.teachers_list(db)


@router.get("/classes")
def classes(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.classes_list(db)


@router.get("/subjects")
def subjects(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.subjects_list(db)


@router.get("/classrooms")
def classrooms(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.classrooms_list(db)


@router.get("/facilities")
def facilities(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.facilities_list(db)


@router.get("/activities")
def activities(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.activities_list(db)


@router.get("/activities/{slug}")
def activities_by_slug(slug: str, current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.activities_list(db, slug)


@router.get("/events")
def events(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.events_list(db)


@router.get("/announcements")
def announcements(current_user: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    return list_service.announcements_list(db)
