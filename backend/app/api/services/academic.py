"""Academic targeting service — the single source of truth for who can see
which teacher-created academic content (assessments, materials).

Visibility rules (all resolved server-side from real database
relationships — never from free-text level strings):

* A content row with target_class_id is visible to students actively
  enrolled in that class, to parents linked to those students, to the
  owning teacher, and to admins.
* A row with is_public=True (and published) is visible to everyone,
  including plain USER accounts and anonymous visitors.
* A published row with no target class and is_public=False stays
  teacher/admin-only (legacy behaviour preserved).
* Drafts (unpublished) are always owner/admin-only regardless of targeting.

Publishing is additionally gated: a teacher may only target classes they
are actually assigned to through TeacherSubject (subject + class must both
match one of their teaching assignments).
"""

from __future__ import annotations

import re
import uuid
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    AcademicYear,
    Class,
    EducationalResource,
    Enrollment,
    Parent,
    Student,
    Teacher,
    TeacherForm,
    TeacherSubject,
    User,
    student_parents,
)


# ---------------------------------------------------------------------------
# Canonical class naming
# ---------------------------------------------------------------------------
#
# Class names are built from the education level's canonical code plus a
# sequential group number: "2BAC1", "1AC2", "TC3". The code is a stable
# institutional identifier (stored on the level row) — never inferred from
# translated display names at display time.

# Arabic ordinal words → digits (first five cover every real level name).
_ARABIC_ORDINALS = {
    "الأولى": "1",
    "الثانية": "2",
    "الثالثة": "3",
    "الرابعة": "4",
    "الخامسة": "5",
}

# English ordinal words → digits (fallback when the Arabic name is absent).
_ENGLISH_ORDINALS = {
    "first": "1",
    "second": "2",
    "third": "3",
    "fourth": "4",
    "fifth": "5",
}

# Levels whose code is a fixed institutional abbreviation rather than an
# ordinal-derived one (الجذع المشترك → TC).
_FIXED_LEVEL_CODES = {
    "الجذع المشترك": "TC",
    "common core": "TC",
}


def canonical_level_code(name_ar: str, name_en: str) -> str:
    """Derive the stable canonical code for an education level.

    Deterministic and language-independent: it reads the Arabic name (the
    institutional naming convention) with an English fallback, so the same
    level always yields the same code regardless of the caller's locale.
    Unknown levels fall back to an uppercase slug of the English name.
    """
    ar = (name_ar or "").strip()
    en = (name_en or "").strip()
    en_lower = en.lower()
    for key, code in _FIXED_LEVEL_CODES.items():
        if key in ar or key in en_lower:
            return code
    if "إعدادي" in ar or "college" in en_lower or "middle" in en_lower:
        for word, digit in _ARABIC_ORDINALS.items():
            if word in ar:
                return f"{digit}AC"
        for word, digit in _ENGLISH_ORDINALS.items():
            if re.search(rf"\b{word}\b", en_lower):
                return f"{digit}AC"
    if "باكالوريا" in ar or "bac" in en_lower:
        for word, digit in _ARABIC_ORDINALS.items():
            if word in ar:
                return f"{digit}BAC"
        for word, digit in _ENGLISH_ORDINALS.items():
            if re.search(rf"\b{word}\b", en_lower):
                return f"{digit}BAC"
    # Fallback: initials of the English name (e.g. "Preparatory Year" → "PY").
    letters = [part[0] for part in re.findall(r"[A-Za-z]+", en) if part]
    return ("".join(letters)[:8] or "LVL").upper()


def class_group_number(class_name: str) -> int | None:
    """Trailing group number of a class name ("2BAC12" → 12), else None."""
    match = re.search(r"(\d+)$", (class_name or "").strip())
    return int(match.group(1)) if match else None


def suggest_class_name(level_code: str, existing_names: list[str]) -> str:
    """Next available class name for a level: canonical code + the first
    unused sequential group number. Never reuses a number that already
    exists, so historical records keep their identifiers."""
    numbers = [n for name in existing_names if (n := class_group_number(name)) is not None]
    return f"{level_code}{(max(numbers) + 1) if numbers else 1}"


# ---------------------------------------------------------------------------
# Teacher scoping
# ---------------------------------------------------------------------------


def teacher_assignment_class_ids(db: Session, teacher_id: uuid.UUID) -> set[uuid.UUID]:
    """Class IDs the teacher is assigned to through TeacherSubject."""
    return set(db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher_id)).all())


def teacher_assignment_pairs(db: Session, teacher_id: uuid.UUID) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """(subject_id, class_id) pairs the teacher is assigned to."""
    return set(
        db.execute(
            select(TeacherSubject.subject_id, TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher_id)
        ).all()
    )


def teacher_can_target(db: Session, teacher: Teacher, subject_id: uuid.UUID | None, class_id: uuid.UUID) -> bool:
    """A teacher may only target a class when they teach the given subject
    in that exact class. A NULL subject matches any subject assignment in
    that class (backward-compatible with unsubjected content)."""
    if subject_id is None:
        return class_id in teacher_assignment_class_ids(db, teacher.id)
    return (subject_id, class_id) in teacher_assignment_pairs(db, teacher.id)


def teacher_classes_detail(db: Session, teacher: Teacher) -> list[dict]:
    """The teacher's teaching assignments as structured rows: class +
    academic level + academic year + subject — the real academic scope."""
    rows = db.execute(
        select(TeacherSubject, Class, AcademicYear)
        .join(Class, TeacherSubject.class_id == Class.id)
        .join(AcademicYear, Class.academic_year_id == AcademicYear.id)
        .where(TeacherSubject.teacher_id == teacher.id)
        .order_by(AcademicYear.name, Class.name)
    ).all()
    from app.models import EducationLevel, Subject

    subject_ids = {ts.subject_id for ts, _, _ in rows}
    level_ids = {klass.level_id for _, klass, _ in rows}
    subjects = {s.id: s for s in db.scalars(select(Subject).where(Subject.id.in_(subject_ids)))} if subject_ids else {}
    levels = {l.id: l for l in db.scalars(select(EducationLevel).where(EducationLevel.id.in_(level_ids)))} if level_ids else {}

    result: list[dict] = []
    for ts, klass, year in rows:
        subject = subjects.get(ts.subject_id)
        level = levels.get(klass.level_id)
        result.append(
            {
                "id": str(ts.id),
                "subject": {"id": str(subject.id), "name_en": subject.name_en, "name_ar": subject.name_ar} if subject else None,
                "class": {"id": str(klass.id), "name": klass.name},
                "level": {"name_en": level.name_en, "name_ar": level.name_ar} if level else None,
                "academic_year": {"id": str(year.id), "name": year.name},
            }
        )
    return result


# ---------------------------------------------------------------------------
# Student / parent scoping
# ---------------------------------------------------------------------------


def student_class_ids(db: Session, student: Student) -> set[uuid.UUID]:
    """Active enrollment class IDs for the student."""
    return set(
        db.scalars(
            select(Enrollment.class_id).where(Enrollment.student_id == student.id, Enrollment.status == "active")
        ).all()
    )


def parent_students(db: Session, user: User) -> list[Student]:
    """Students explicitly linked to this parent account via student_parents."""
    return list(
        db.scalars(
            select(Student)
            .join(student_parents, student_parents.c.student_id == Student.id)
            .join(Parent, Parent.id == student_parents.c.parent_id)
            .where(Parent.user_id == user.id)
        ).all()
    )


# ---------------------------------------------------------------------------
# Content visibility
# ---------------------------------------------------------------------------


def _resolve_student(db: Session, user: User) -> Student | None:
    """Resolve the Student profile for a user. Uses an explicit query —
    never the lazy relationship — so stale identity-map state can never
    widen or narrow the scope."""
    if user.student is not None:
        return user.student
    return db.scalar(select(Student).where(Student.user_id == user.id))


def _resolve_teacher_profile(db: Session, user: User) -> Teacher | None:
    if user.teacher is not None:
        return user.teacher
    return db.scalar(select(Teacher).where(Teacher.user_id == user.id))


def _enrollment_class_ids(db: Session, user: User) -> set[uuid.UUID]:
    student = _resolve_student(db, user)
    if student is None:
        return set()
    return student_class_ids(db, student)


def _parent_child_class_ids(db: Session, user: User) -> set[uuid.UUID]:
    ids: set[uuid.UUID] = set()
    for child in parent_students(db, user):
        ids |= student_class_ids(db, child)
    return ids


def student_profile(db: Session, user: User) -> Student | None:
    """Public alias for the student resolver used by the routes."""
    return _resolve_student(db, user)


def teacher_profile(db: Session, user: User) -> Teacher | None:
    return _resolve_teacher_profile(db, user)


def visible_forms_filter(db: Session, user: User):
    """SQLAlchemy criterion for TeacherForm rows visible to *user*.

    Applies to assessments AND registration forms; the caller adds the
    assessment_type IS NULL / IS NOT NULL predicate.
    """
    from sqlalchemy import and_

    is_admin = user.role.name in ("SUPER_ADMIN", "ADMIN")
    if is_admin:
        return None  # admins see everything

    if user.role.name == "TEACHER":
        teacher = _resolve_teacher_profile(db, user)
        if teacher is None:
            return and_(TeacherForm.is_public.is_(True), TeacherForm.is_published.is_(True))
        return or_(
            TeacherForm.teacher_id == teacher.id,  # own content incl. drafts
            and_(TeacherForm.is_public.is_(True), TeacherForm.is_published.is_(True)),
        )

    if user.role.name == "STUDENT":
        class_ids = _enrollment_class_ids(db, user)
        targeted = (
            and_(
                TeacherForm.is_published.is_(True),
                TeacherForm.target_class_id.in_(class_ids),
                TeacherForm.is_public.is_(False),
            )
            if class_ids
            else None
        )
        public_part = and_(TeacherForm.is_public.is_(True), TeacherForm.is_published.is_(True))
        return or_(public_part, targeted) if targeted is not None else public_part

    if user.role.name == "PARENT":
        class_ids = _parent_child_class_ids(db, user)
        targeted = (
            and_(
                TeacherForm.is_published.is_(True),
                TeacherForm.target_class_id.in_(class_ids),
                TeacherForm.is_public.is_(False),
            )
            if class_ids
            else None
        )
        public_part = and_(TeacherForm.is_public.is_(True), TeacherForm.is_published.is_(True))
        return or_(public_part, targeted) if targeted is not None else public_part

    # Plain USER: only explicitly public published content.
    return and_(TeacherForm.is_public.is_(True), TeacherForm.is_published.is_(True))


def visible_resources_filter(db: Session, user: User):
    """Same criterion for EducationalResource rows (materials)."""
    from sqlalchemy import and_

    is_admin = user.role.name in ("SUPER_ADMIN", "ADMIN")
    if is_admin:
        return None

    published = EducationalResource.published_at.isnot(None)

    if user.role.name == "TEACHER":
        teacher = _resolve_teacher_profile(db, user)
        if teacher is None:
            return and_(EducationalResource.is_public.is_(True), published)
        return or_(
            EducationalResource.created_by_id == user.id,
            and_(EducationalResource.is_public.is_(True), published),
        )

    if user.role.name == "STUDENT":
        class_ids = _enrollment_class_ids(db, user)
        targeted = (
            and_(EducationalResource.target_class_id.in_(class_ids), EducationalResource.is_public.is_(False))
            if class_ids
            else None
        )
        public_part = and_(EducationalResource.is_public.is_(True))
        return or_(public_part, targeted) if targeted is not None else public_part

    if user.role.name == "PARENT":
        class_ids = _parent_child_class_ids(db, user)
        targeted = (
            and_(EducationalResource.target_class_id.in_(class_ids), EducationalResource.is_public.is_(False))
            if class_ids
            else None
        )
        public_part = and_(EducationalResource.is_public.is_(True))
        return or_(public_part, targeted) if targeted is not None else public_part

    return and_(EducationalResource.is_public.is_(True))


def can_access_material(db: Session, user: User, row: EducationalResource) -> bool:
    """Single-row equivalent of the material list visibility rules.

    Staff see every material. A teacher may always read their own rows,
    including drafts. Everyone else (students, parents, plain users and other
    teachers) needs a published row that also matches
    :func:`visible_resources_filter`. Drafts therefore never leak through the
    download endpoint even when a student is enrolled in the targeted class.
    """
    if getattr(row, "deleted_at", None) is not None:
        return False
    if user.role.name in ("SUPER_ADMIN", "ADMIN"):
        return True
    if row.created_by_id == user.id:
        return True
    if row.published_at is None:
        return False
    criterion = visible_resources_filter(db, user)
    if criterion is None:
        return True
    return (
        db.scalar(
            select(EducationalResource.id).where(
                EducationalResource.id == row.id,
                criterion,
            )
        )
        is not None
    )


def material_url(row: EducationalResource) -> str | None:
    """Resolve the consumer-facing URL for a material.

    File-backed materials are private: their only address is the authenticated
    backend download route. Link-only materials keep the stored external or
    site-relative URL.
    """
    if getattr(row, "filename", None):
        return f"/api/materials/{row.id}/download"
    return row.url


def serialize_material_for_staff(row: EducationalResource) -> dict:
    """Teacher-owned material payload (teacher workspace and admin library)."""
    return {
        "id": str(row.id),
        "title": row.title,
        "description": row.description,
        "material_type": row.type,
        "url": material_url(row),
        "subject_id": str(row.subject_id) if row.subject_id else None,
        "academic_level": row.academic_level,
        "term": row.term,
        "due_at": row.due_at.isoformat() if row.due_at else None,
        "is_published": row.published_at is not None,
        "target_class_id": str(row.target_class_id) if row.target_class_id else None,
        "is_public": row.is_public,
        "filename": row.filename,
        "size_bytes": row.size_bytes,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def serialize_assessment_for_student(form: TeacherForm) -> dict:
    subject = form.subject
    return {
        "id": str(form.id),
        "title": form.title,
        "description": form.description,
        "assessment_type": form.assessment_type,
        "subject": {"name_en": subject.name_en, "name_ar": subject.name_ar} if subject else None,
        "event_date": form.event_date.isoformat(),
        "event_time": form.event_time.isoformat() if form.event_time else None,
        "term": form.term,
        "instructions": form.instructions,
        "is_public": form.is_public,
        "target_class_id": str(form.target_class_id) if form.target_class_id else None,
    }


def serialize_material_for_student(row: EducationalResource) -> dict:
    subject = row.subject
    return {
        "id": str(row.id),
        "title": row.title,
        "description": row.description,
        "material_type": row.type,
        "url": material_url(row),
        "subject": {"name_en": subject.name_en, "name_ar": subject.name_ar} if subject else None,
        "term": row.term,
        "due_at": row.due_at.isoformat() if row.due_at else None,
        "is_public": row.is_public,
        "target_class_id": str(row.target_class_id) if row.target_class_id else None,
        "filename": row.filename,
        "size_bytes": row.size_bytes,
    }
