from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import academic as academic_service
from app.db.session import get_db
from app.models import AcademicYear, Class, EducationalResource, Enrollment, RoleName, TeacherForm, User, student_parents

from sqlalchemy import or_

# Parents may only access records linked to them through student_parents —
# never by student id, never by class name. Every query joins through the
# parent link so an unrelated student's data is unreachable.
router = APIRouter(prefix="/parent", tags=["parent"])


def _children(db: Session, user: User) -> list:
    return academic_service.parent_students(db, user)


def _serialize_child(db: Session, child) -> dict:
    from app.models import EducationLevel

    enrollments = (
        db.scalars(
            select(Enrollment)
            .where(Enrollment.student_id == child.id, Enrollment.status == "active")
            .join(Class, Enrollment.class_id == Class.id)
        ).all()
    )
    classes = []
    for enrollment in enrollments:
        klass = db.get(Class, enrollment.class_id)
        if not klass:
            continue
        year = db.get(AcademicYear, klass.academic_year_id)
        level = db.get(EducationLevel, klass.level_id)
        classes.append(
            {
                "id": str(klass.id),
                "name": klass.name,
                "level": {"name_en": level.name_en, "name_ar": level.name_ar} if level else None,
                "academic_year": year.name if year else None,
            }
        )
    user = db.get(User, child.user_id) if child.user_id else None
    return {
        "id": str(child.id),
        "full_name": user.full_name if user else None,
        "student_number": child.student_number,
        "date_of_birth": child.date_of_birth.isoformat() if child.date_of_birth else None,
        "classes": classes,
    }


@router.get("/dashboard")
def dashboard(current_user: User = Depends(require_roles(RoleName.PARENT)), db: Session = Depends(get_db)):
    children = _children(db, current_user)
    # Child-bound academic content, authorization-checked per child class.
    assessments = _visible_child_assessments(db, current_user)
    materials = _visible_child_materials(db, current_user)
    return {
        "children": [_serialize_child(db, child) for child in children],
        "assessments": assessments,
        "materials": materials,
    }


@router.get("/children")
def children(current_user: User = Depends(require_roles(RoleName.PARENT)), db: Session = Depends(get_db)):
    return {"students": [_serialize_child(db, child) for child in _children(db, current_user)]}


@router.get("/assessments")
def child_assessments(current_user: User = Depends(require_roles(RoleName.PARENT)), db: Session = Depends(get_db)):
    return _visible_child_assessments(db, current_user)


@router.get("/materials")
def child_materials(current_user: User = Depends(require_roles(RoleName.PARENT)), db: Session = Depends(get_db)):
    return _visible_child_materials(db, current_user)


def _visible_child_assessments(db: Session, user: User) -> list[dict]:
    criterion = academic_service.visible_forms_filter(db, user)
    stmt = select(TeacherForm).where(TeacherForm.assessment_type.isnot(None))
    if criterion is not None:
        stmt = stmt.where(criterion)
    rows = db.scalars(stmt.order_by(TeacherForm.event_date.asc()).limit(100)).all()
    return [academic_service.serialize_assessment_for_student(f) for f in rows]


def _visible_child_materials(db: Session, user: User) -> list[dict]:
    criterion = academic_service.visible_resources_filter(db, user)
    stmt = select(EducationalResource).where(
        EducationalResource.deleted_at.is_(None),
        EducationalResource.published_at.isnot(None),
    )
    if criterion is not None:
        stmt = stmt.where(criterion)
    rows = db.scalars(stmt.order_by(EducationalResource.created_at.desc()).limit(100)).all()
    return [academic_service.serialize_material_for_student(r) for r in rows]
