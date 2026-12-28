from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import academic as academic_service
from app.api.services import lists as list_service
from app.api.services import overview as overview_service
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import EducationalResource, Enrollment, RoleName, Student, Teacher, TeacherSubject, TeacherForm, User

# Students may only ever read their own records: every helper below resolves the
# Student row from the authenticated user, so no id parameter can widen scope.
# Academic content (assessments, materials) is filtered server-side by the
# student's active enrollments — the frontend never receives other classes'
# rows to hide.
router = APIRouter(prefix="/student", tags=["student"])


@router.get("/dashboard")
def dashboard(
    current_user: User = Depends(require_roles(RoleName.STUDENT)),
    db: Session = Depends(get_db),
):
    return overview_service.student_overview(db, current_user)


@router.get("/classes")
def classes(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return list_service.student_classes_list(db, current_user)


@router.get("/schedule")
def schedule(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return overview_service.student_overview(db, current_user)["schedule_today"]


@router.get("/assignments")
def assignments(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return list_service.student_assignments_list(db, current_user)


@router.get("/grades")
def grades(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return list_service.student_grades_list(db, current_user)


@router.get("/assessments")
def assessments(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    """Assessments visible to this student: published content targeted at one
    of their active classes, plus explicitly public assessments. Filtering
    happens in SQL via the academic service — never in the serializer."""
    criterion = academic_service.visible_forms_filter(db, current_user)
    stmt = select(TeacherForm).where(TeacherForm.assessment_type.isnot(None))
    if criterion is not None:
        stmt = stmt.where(criterion)
    rows = db.scalars(stmt.order_by(TeacherForm.event_date.asc()).limit(100)).all()
    return [academic_service.serialize_assessment_for_student(f) for f in rows]


@router.get("/materials")
def materials(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    """Materials visible to this student: published materials targeted at one
    of their active classes, plus explicitly public materials."""
    criterion = academic_service.visible_resources_filter(db, current_user)
    stmt = select(EducationalResource).where(
        EducationalResource.deleted_at.is_(None),
        EducationalResource.published_at.isnot(None),
    )
    if criterion is not None:
        stmt = stmt.where(criterion)
    rows = db.scalars(stmt.order_by(EducationalResource.created_at.desc()).limit(100)).all()
    return [academic_service.serialize_material_for_student(r) for r in rows]


@router.get("/activities")
def activities(current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return list_service.activities_list(db)


@router.get("/activities/{slug}")
def activities_by_slug(slug: str, current_user: User = Depends(require_roles(RoleName.STUDENT)), db: Session = Depends(get_db)):
    return list_service.activities_list(db, slug)


# ---------------------------------------------------------------------------
# Teacher-managed student suspension (section-scoped)
# ---------------------------------------------------------------------------
#
# A teacher may suspend/reactivate a STUDENT, but only when the student is
# actively enrolled in one of the exact sections the teacher is assigned to
# (TeacherSubject). This prevents a teacher from suspending arbitrary students
# outside their authorization. Suspension flips is_active=False, which the
# current_user dependency enforces on every protected request.


class StudentSuspendIn(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


def _teacher_managed_student(db: Session, teacher_user: User, student_id) -> Student:
    teacher = db.scalar(select(Teacher).where(Teacher.user_id == teacher_user.id))
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a teacher account")
    assigned_class_ids = set(
        db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher.id)).all()
    )
    if not assigned_class_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No assigned sections")
    enrollment = db.scalar(
        select(Enrollment).where(
            Enrollment.student_id == student_id,
            Enrollment.status == "active",
            Enrollment.class_id.in_(assigned_class_ids),
        )
    )
    if enrollment is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this student")
    student = db.get(Student, student_id)
    if student is None or student.user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return student


@router.post("/{student_id}/suspend", dependencies=[Depends(require_roles(RoleName.TEACHER))])
def suspend_student(
    student_id: UUID,
    payload: StudentSuspendIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    student = _teacher_managed_student(db, actor, student_id)
    student.user.is_active = False
    db.add(student.user)
    record_audit(db, actor, "student.suspended", "user", str(student.user.id))
    db.commit()
    return {"status": "suspended"}


@router.post("/{student_id}/reactivate", dependencies=[Depends(require_roles(RoleName.TEACHER))])
def reactivate_student(
    student_id: UUID,
    payload: StudentSuspendIn,
    actor: User = Depends(require_roles(RoleName.TEACHER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    student = _teacher_managed_student(db, actor, student_id)
    student.user.is_active = True
    db.add(student.user)
    record_audit(db, actor, "student.reactivated", "user", str(student.user.id))
    db.commit()
    return {"status": "reactivated"}
