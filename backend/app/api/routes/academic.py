"""Admin academic-structure management: teaching assignments, student
class placement, and parent-student links.

Assignment creation is ADMIN/SUPER_ADMIN-only by design — teachers cannot
self-assign to arbitrary classes (the teacher routes enforce the same rule
when content targets a class). All mutations audit-logged.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.api.services import academic as academic_service
from app.api.services.common import record_audit
from app.db.session import get_db
from app.models import (
    AcademicBranch,
    AcademicYear,
    Class,
    EducationLevel,
    Enrollment,
    Parent,
    RoleName,
    Student,
    Subject,
    Teacher,
    TeacherSubject,
    User,
    student_parents,
)

router = APIRouter(prefix="/academic", tags=["academic"])

ADMIN_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN)


class TeachingAssignmentIn(BaseModel):
    teacher_id: UUID
    subject_id: UUID
    class_id: UUID


class ClassCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    level_id: UUID
    room: str | None = Field(default=None, max_length=40)
    # Required when the level has requires_branch=True; must belong to the
    # level. Validated server-side.
    branch_id: UUID | None = None


class BranchCreateIn(BaseModel):
    name_en: str = Field(min_length=2, max_length=120)
    name_ar: str = Field(min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    level_id: UUID
    parent_branch_id: UUID | None = None


class BranchUpdateIn(BaseModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    name_ar: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    parent_branch_id: UUID | None = None
    is_active: bool | None = None


class ClassUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    room: str | None = Field(default=None, max_length=40)


class StudentPlacementIn(BaseModel):
    student_id: UUID
    class_id: UUID
    academic_year_id: UUID | None = None


class ParentLinkIn(BaseModel):
    parent_id: UUID
    student_id: UUID
    relationship: str | None = None


# ---------------------------------------------------------------------------
# Reference data for the admin UI pickers
# ---------------------------------------------------------------------------


@router.get("/people")
def people(
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Students, parents and teachers with their profile IDs so the admin
    UI can drive the placement/link/assignment pickers."""
    student_rows = db.execute(select(Student, User).join(User, Student.user_id == User.id, isouter=True).limit(500)).all()
    parent_rows = db.execute(select(Parent, User).join(User, Parent.user_id == User.id, isouter=True).limit(500)).all()
    teacher_rows = db.execute(select(Teacher, User).join(User, Teacher.user_id == User.id, isouter=True).limit(500)).all()
    return {
        "students": [
            {"id": str(s.id), "name": (u.full_name if u else s.student_number), "student_number": s.student_number}
            for s, u in student_rows
        ],
        "parents": [
            {"id": str(p.id), "name": u.full_name if u else "", "email": u.email if u else ""}
            for p, u in parent_rows
        ],
        "teachers": [
            {"id": str(t.id), "name": u.full_name if u else "", "email": u.email if u else "", "employee_number": t.employee_number}
            for t, u in teacher_rows
        ],
        "subjects": [
            {"id": str(s.id), "name_en": s.name_en, "name_ar": s.name_ar}
            for s in db.scalars(select(Subject).order_by(Subject.name_en)).all()
        ],
    }


def _klass_year(klass: Class):
    """Class rows are always attached to a session — use it for the lookup."""
    session = klass._sa_instance_state.session  # type: ignore[attr-defined]
    return session.get(AcademicYear, klass.academic_year_id)


def _serialize_class(klass: Class) -> dict:
    level = klass.level
    year_row = _klass_year(klass) if klass.academic_year_id is not None else None
    branch = klass.branch
    return {
        "id": str(klass.id),
        "name": klass.name,
        "room": klass.room,
        "level": {"id": str(level.id), "name_en": level.name_en, "name_ar": level.name_ar} if level else None,
        "academic_year": {"id": str(year_row.id), "name": year_row.name} if year_row else None,
        "branch": {"id": str(branch.id), "name_en": branch.name_en, "name_ar": branch.name_ar, "code": branch.code} if branch else None,
    }


@router.get("/structure")
def academic_structure(
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Full academic structure: years, levels, classes — for admin pickers.

    Each level carries its canonical code and the suggested next class name
    (code + first unused sequential group number), so the admin class-creation
    form can prefill a collision-free name."""
    years = db.scalars(select(AcademicYear).order_by(AcademicYear.name.desc())).all()
    levels = db.scalars(select(EducationLevel).order_by(EducationLevel.name_en)).all()
    classes = db.scalars(select(Class).join(AcademicYear, Class.academic_year_id == AcademicYear.id).order_by(AcademicYear.name, Class.name)).all()
    active_year = db.scalar(select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc()))
    classes_by_level: dict = {}
    if active_year is not None:
        for klass in db.scalars(select(Class).where(Class.academic_year_id == active_year.id)).all():
            classes_by_level.setdefault(str(klass.level_id), []).append(klass.name)
    return {
        "academic_years": [{"id": str(y.id), "name": y.name, "is_active": y.is_active, "starts_on": y.starts_on.isoformat() if y.starts_on else None, "ends_on": y.ends_on.isoformat() if y.ends_on else None} for y in years],
        "levels": [
            {
                "id": str(level.id),
                "name_en": level.name_en,
                "name_ar": level.name_ar,
                "stage": level.stage,
                "code": level.code,
                "requires_branch": level.requires_branch,
                "next_class_name": academic_service.suggest_class_name(level.code or "", classes_by_level.get(str(level.id), [])),
            }
            for level in levels
        ],
        "classes": [_serialize_class(c) for c in classes],
    }


# ---------------------------------------------------------------------------
# Academic branches (streams) — administrator-managed reference data
# ---------------------------------------------------------------------------


def _serialize_branch(branch: AcademicBranch) -> dict:
    return {
        "id": str(branch.id),
        "name_en": branch.name_en,
        "name_ar": branch.name_ar,
        "code": branch.code,
        "level_id": str(branch.level_id),
        "parent_branch_id": str(branch.parent_branch_id) if branch.parent_branch_id else None,
        "is_active": branch.is_active,
    }


@router.get("/branches", response_model=list[dict])
def list_branches(
    level_id: UUID | None = None,
    include_inactive: bool = False,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Academic branches (streams) for the admin pickers. When level_id is
    given, only branches of that level are returned — the valid choices for
    the selected level."""
    stmt = select(AcademicBranch).order_by(AcademicBranch.name_en)
    if level_id is not None:
        stmt = stmt.where(AcademicBranch.level_id == level_id)
    if not include_inactive:
        stmt = stmt.where(AcademicBranch.is_active.is_(True))
    return [_serialize_branch(b) for b in db.scalars(stmt).all()]


@router.post("/branches", status_code=status.HTTP_201_CREATED)
def create_branch(
    payload: BranchCreateIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Add an academic branch (optionally under a parent stream)."""
    level = db.get(EducationLevel, payload.level_id)
    if not level:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Education level not found")
    if payload.parent_branch_id is not None:
        parent = db.get(AcademicBranch, payload.parent_branch_id)
        if not parent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent branch not found")
        if parent.level_id != level.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The parent branch does not belong to the selected education level",
            )
    if payload.code:
        code = payload.code.strip().upper()
        duplicate = db.scalar(
            select(AcademicBranch).where(AcademicBranch.code == code, AcademicBranch.level_id == level.id)
        )
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A branch with this code already exists in this education level")
    else:
        code = None
    branch = AcademicBranch(
        name_en=payload.name_en.strip(),
        name_ar=payload.name_ar.strip(),
        code=code,
        level_id=level.id,
        parent_branch_id=payload.parent_branch_id,
    )
    db.add(branch)
    record_audit(db, actor, "academic.branch_created", "branch", str(branch.id))
    db.commit()
    db.refresh(branch)
    return _serialize_branch(branch)


@router.patch("/branches/{branch_id}")
def update_branch(
    branch_id: UUID,
    payload: BranchUpdateIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Edit a branch or deactivate it. Deactivation is non-destructive:
    historical classes and enrollments keep their branch reference."""
    branch = db.get(AcademicBranch, branch_id)
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if payload.code is not None:
        code = payload.code.strip().upper()
        duplicate = db.scalar(
            select(AcademicBranch).where(
                AcademicBranch.code == code,
                AcademicBranch.level_id == branch.level_id,
                AcademicBranch.id != branch.id,
            )
        )
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A branch with this code already exists in this education level")
        branch.code = code
    if payload.name_en is not None:
        branch.name_en = payload.name_en.strip()
    if payload.name_ar is not None:
        branch.name_ar = payload.name_ar.strip()
    if payload.parent_branch_id is not None:
        parent = db.get(AcademicBranch, payload.parent_branch_id)
        if not parent or parent.level_id != branch.level_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The parent branch does not belong to the same education level",
            )
        branch.parent_branch_id = parent.id
    if payload.is_active is not None:
        branch.is_active = payload.is_active
    db.add(branch)
    record_audit(db, actor, "academic.branch_updated", "branch", str(branch.id))
    db.commit()
    db.refresh(branch)
    return _serialize_branch(branch)


@router.delete("/branches/{branch_id}")
def delete_branch(
    branch_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Remove a branch — only when no class uses it. Branches referenced by
    classes are deactivated instead (see PATCH is_active=false)."""
    branch = db.get(AcademicBranch, branch_id)
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    used = db.scalar(select(func.count(Class.id)).where(Class.branch_id == branch.id))
    if used:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This branch has classes and cannot be removed — deactivate it instead",
        )
    record_audit(db, actor, "academic.branch_deleted", "branch", str(branch.id))
    db.delete(branch)
    db.commit()
    return {"detail": "deleted"}


@router.post("/classes", status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreateIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Add a class/group under an education level for the active academic
    year. Duplicate class names inside the same level and academic year are
    rejected. Classes are never hard-deleted through the API — historical
    enrollments and records must stay referentially intact."""
    level = db.get(EducationLevel, payload.level_id)
    if not level:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Education level not found")
    branch = None
    if level.requires_branch:
        if payload.branch_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="This education level requires an academic branch selection",
            )
        branch = db.get(AcademicBranch, payload.branch_id)
        if not branch:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic branch not found")
        if not branch.is_active:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The selected academic branch is not active")
        if branch.level_id != level.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected branch does not belong to the selected education level",
            )
    elif payload.branch_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The selected education level does not use academic branches",
        )
    active_year = db.scalar(select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.name.desc()))
    if not active_year:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No active academic year is configured",
        )
    duplicate = db.scalar(
        select(Class).where(
            Class.name == payload.name.strip(),
            Class.level_id == level.id,
            Class.academic_year_id == active_year.id,
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A class with this name already exists in this level and academic year",
        )
    klass = Class(name=payload.name.strip(), level_id=level.id, academic_year_id=active_year.id, room=payload.room, branch_id=branch.id if branch else None)
    db.add(klass)
    record_audit(db, actor, "academic.class_created", "class", str(klass.id))
    db.commit()
    db.refresh(klass)
    return _serialize_class(klass)


@router.patch("/classes/{class_id}")
def update_class(
    class_id: UUID,
    payload: ClassUpdateIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Rename a class/group or change its room (non-destructive edit).

    Relationships are UUID-based, so a rename never breaks enrollments,
    assignments or history. Duplicate names inside the same level and
    academic year are rejected with 409."""
    from app.models import AcademicYear

    klass = db.get(Class, class_id)
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    new_name = payload.name.strip() if payload.name is not None else klass.name
    duplicate = db.scalar(
        select(Class).where(
            Class.name == new_name,
            Class.level_id == klass.level_id,
            Class.academic_year_id == klass.academic_year_id,
            Class.id != klass.id,
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A class with this name already exists in this level and academic year",
        )
    klass.name = new_name
    if payload.room is not None:
        klass.room = payload.room
    db.add(klass)
    record_audit(db, actor, "academic.class_updated", "class", str(klass.id))
    db.commit()
    db.refresh(klass)
    return _serialize_class(klass)


@router.delete("/classes/{class_id}")
def delete_class(
    class_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Remove a class/group — only when no records depend on it.

    Historical safety: a class with enrollments, teacher assignments,
    timetables, homework, attendance, grades or targeted notifications is
    refused with 409 so academic history is never destroyed. Only unused
    classes (e.g. created by mistake) can be removed."""
    from app.models import (
        Assignment,
        Attendance,
        Enrollment,
        Notification,
        TeacherForm,
        TeacherSubject,
        Timetable,
    )

    klass = db.get(Class, class_id)
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    # Direct class dependencies. Grades belong to students (never to
    # classes), so they are protected transitively through enrollments.
    dependents = {
        "enrollments": (Enrollment, Enrollment.class_id),
        "teaching assignments": (TeacherSubject, TeacherSubject.class_id),
        "timetables": (Timetable, Timetable.class_id),
        "homework": (Assignment, Assignment.class_id),
        "attendance": (Attendance, Attendance.class_id),
        "assessments": (TeacherForm, TeacherForm.target_class_id),
        "targeted notifications": (Notification, Notification.target_class_id),
    }
    for label, (model, column) in dependents.items():
        count = db.scalar(select(func.count(model.id)).where(column == klass.id))
        if count:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This class has {label} and cannot be removed",
            )
    record_audit(db, actor, "academic.class_deleted", "class", str(klass.id))
    db.delete(klass)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Teaching assignments (teacher -> subject + class)
# ---------------------------------------------------------------------------


@router.get("/assignments")
def list_assignments(
    teacher_id: UUID | None = None,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(TeacherSubject).order_by(TeacherSubject.created_at.desc())
    if teacher_id is not None:
        stmt = stmt.where(TeacherSubject.teacher_id == teacher_id)
    rows = db.scalars(stmt.limit(500)).all()
    teacher_ids = {r.teacher_id for r in rows}
    teachers = {
        t.id: t
        for t in db.scalars(select(Teacher).where(Teacher.id.in_(teacher_ids)))
    } if teacher_ids else {}
    user_by_teacher: dict = {}
    if teachers:
        user_ids = {t.user_id for t in teachers.values() if t.user_id}
        if user_ids:
            user_by_teacher = {
                t_id: u
                for t_id, u in db.execute(
                    select(Teacher.id, User).join(User, Teacher.user_id == User.id).where(Teacher.id.in_(teacher_ids))
                ).all()
            }
    result = []
    for row in rows:
        teacher = teachers.get(row.teacher_id)
        user = user_by_teacher.get(row.teacher_id)
        klass = db.get(Class, row.class_id)
        subject = db.get(Subject, row.subject_id)
        result.append(
            {
                "id": str(row.id),
                "teacher": {"id": str(row.teacher_id), "name": user.full_name if user else (teacher.employee_number if teacher else "")},
                "subject": {"id": str(row.subject_id), "name_en": subject.name_en, "name_ar": subject.name_ar} if subject else None,
                "class": _serialize_class(klass) if klass else None,
            }
        )
    return result


@router.post("/assignments", status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: TeachingAssignmentIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    teacher = db.get(Teacher, payload.teacher_id)
    if not teacher:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    subject = db.get(Subject, payload.subject_id)
    if not subject:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    klass = db.get(Class, payload.class_id)
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    duplicate = db.scalar(
        select(TeacherSubject).where(
            TeacherSubject.teacher_id == teacher.id,
            TeacherSubject.subject_id == subject.id,
            TeacherSubject.class_id == klass.id,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This teaching assignment already exists")
    row = TeacherSubject(teacher_id=teacher.id, subject_id=subject.id, class_id=klass.id)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        # Concurrent create hit the (teacher, subject, class) unique
        # constraint — same conflict as the check above, reported as 409.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This teaching assignment already exists") from None
    record_audit(db, actor, "academic.assignment_created", "teacher_subject", str(row.id))
    db.commit()
    return {
        "id": str(row.id),
        "teacher_id": str(teacher.id),
        "subject": {"id": str(subject.id), "name_en": subject.name_en, "name_ar": subject.name_ar},
        "class": _serialize_class(klass),
    }


@router.delete("/assignments/{assignment_id}")
def delete_assignment(
    assignment_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    row = db.get(TeacherSubject, assignment_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
    record_audit(db, actor, "academic.assignment_deleted", "teacher_subject", str(row.id))
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Student placement (student -> class + academic year)
# ---------------------------------------------------------------------------


@router.post("/placements", status_code=status.HTTP_201_CREATED)
def place_student(
    payload: StudentPlacementIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    student = db.get(Student, payload.student_id)
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    klass = db.get(Class, payload.class_id)
    if not klass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    if payload.academic_year_id is not None and payload.academic_year_id != klass.academic_year_id:
        # An enrollment must stay inside the class's own academic year — a
        # mismatched year would corrupt every downstream year join.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="academic_year_id must match the class's academic year",
        )
    year_id = klass.academic_year_id
    # Deactivate previous placements so the student has one active class.
    previous = db.scalars(
        select(Enrollment).where(Enrollment.student_id == student.id, Enrollment.status == "active")
    ).all()
    for row in previous:
        row.status = "transferred"
        db.add(row)
    enrollment = Enrollment(student_id=student.id, class_id=klass.id, academic_year_id=year_id, status="active")
    db.add(enrollment)
    db.flush()
    record_audit(db, actor, "academic.student_placed", "enrollment", str(enrollment.id))
    db.commit()
    return {
        "id": str(enrollment.id),
        "student_id": str(student.id),
        "class": _serialize_class(klass),
    }


@router.delete("/placements/{enrollment_id}")
def remove_placement(
    enrollment_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    row = db.get(Enrollment, enrollment_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enrollment not found")
    record_audit(db, actor, "academic.placement_removed", "enrollment", str(row.id))
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


# ---------------------------------------------------------------------------
# Parent-student links
# ---------------------------------------------------------------------------


@router.get("/parent-links")
def list_parent_links(
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(select(student_parents)).all()
    student_ids = {r.student_id for r in rows}
    parent_ids = {r.parent_id for r in rows}
    students = {s.id: s for s in db.scalars(select(Student).where(Student.id.in_(student_ids)))} if student_ids else {}
    parents = {p.id: p for p in db.scalars(select(Parent).where(Parent.id.in_(parent_ids)))} if parent_ids else {}
    result = []
    for r in rows:
        student = students.get(r.student_id)
        parent = parents.get(r.parent_id)
        parent_user = db.get(User, parent.user_id) if parent and parent.user_id else None
        student_user = db.get(User, student.user_id) if student and student.user_id else None
        result.append(
            {
                "student_id": str(r.student_id),
                "student_name": student_user.full_name if student_user else (student.student_number if student else ""),
                "parent_id": str(r.parent_id),
                "parent_name": parent_user.full_name if parent_user else "",
                "relationship": r.relationship,
            }
        )
    return result


@router.post("/parent-links", status_code=status.HTTP_201_CREATED)
def link_parent(
    payload: ParentLinkIn,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    parent = db.get(Parent, payload.parent_id)
    if not parent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")
    student = db.get(Student, payload.student_id)
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    exists = db.execute(
        select(student_parents).where(
            student_parents.c.parent_id == parent.id, student_parents.c.student_id == student.id
        )
    ).first()
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This parent-student link already exists")
    try:
        db.execute(
            student_parents.insert().values(
                parent_id=parent.id, student_id=student.id, relationship=payload.relationship
            )
        )
    except IntegrityError:
        # Racing duplicate hit the composite PK — same conflict, 409 not 500.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This parent-student link already exists") from None
    record_audit(db, actor, "academic.parent_linked", "student", str(student.id))
    db.commit()
    return {"parent_id": str(parent.id), "student_id": str(student.id), "relationship": payload.relationship}


@router.delete("/parent-links")
def unlink_parent(
    parent_id: UUID,
    student_id: UUID,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    parent = db.get(Parent, parent_id)
    if not parent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")
    student = db.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    db.execute(
        student_parents.delete().where(
            student_parents.c.parent_id == parent.id, student_parents.c.student_id == student.id
        )
    )
    record_audit(db, actor, "academic.parent_unlinked", "student", str(student.id))
    db.commit()
    return {"detail": "deleted"}
