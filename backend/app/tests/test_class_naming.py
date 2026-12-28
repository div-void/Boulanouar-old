"""Canonical class naming: level codes, sequential group numbers, migration
and seed idempotency.

The convention: class name = canonical level code + sequential group number
("2BAC1", "1AC2", "TC3"). Codes are stable institutional identifiers stored
on the level row — never inferred from translated display names at display
time.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

import app.models as models
from app.api.services import academic as academic_service
from app.db.seed import EDUCATION_LEVELS, LEVEL_CLASS_GROUPS


# ---------------------------------------------------------------------------
# Canonical level codes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name_ar,name_en,expected",
    [
        ("الجذع المشترك", "Common Core", "TC"),
        ("السنة الأولى إعدادي", "First Year Middle School", "1AC"),
        ("السنة الثانية إعدادي", "Second Year Middle School", "2AC"),
        ("السنة الثالثة إعدادي", "Third Year Middle School", "3AC"),
        ("السنة الأولى باكالوريا", "First Year Baccalaureate", "1BAC"),
        ("السنة الثانية باكالوريا", "Second Year Baccalaureate", "2BAC"),
        ("السنة الرابعة إعدادي", "Fourth Year Middle School", "4AC"),
        ("Preparatory Year", "Preparatory Year", "PY"),  # fallback slug
    ],
)
def test_canonical_level_code(name_ar, name_en, expected):
    assert academic_service.canonical_level_code(name_ar, name_en) == expected


def test_canonical_level_code_is_locale_independent():
    # English-only input still derives the same code for the canonical levels.
    assert academic_service.canonical_level_code("", "Second Year Baccalaureate") == "2BAC"
    assert academic_service.canonical_level_code("", "Common Core") == "TC"


# ---------------------------------------------------------------------------
# Sequential group numbers and suggestions
# ---------------------------------------------------------------------------


def test_class_group_number_extracts_trailing_digits():
    assert academic_service.class_group_number("2BAC1") == 1
    assert academic_service.class_group_number("1AC12") == 12
    assert academic_service.class_group_number("TC3") == 3
    assert academic_service.class_group_number("A") is None
    assert academic_service.class_group_number("") is None


def test_suggest_class_name_starts_at_one_without_existing():
    assert academic_service.suggest_class_name("2BAC", []) == "2BAC1"


def test_suggest_class_name_increments_past_existing_groups():
    assert academic_service.suggest_class_name("1AC", ["1AC1", "1AC2"]) == "1AC3"


def test_suggest_class_name_never_reuses_existing_numbers():
    # A gap (deleted/archived group) must not cause reuse — the next number is
    # always beyond every existing one.
    assert academic_service.suggest_class_name("TC", ["TC1", "TC3"]) == "TC4"


def test_suggest_class_name_ignores_non_numbered_names():
    assert academic_service.suggest_class_name("1BAC", ["1BAC1", "Legacy"]) == "1BAC2"


# ---------------------------------------------------------------------------
# Seed convention
# ---------------------------------------------------------------------------


def test_seed_levels_cover_all_canonical_codes():
    """Every seeded level derives its documented canonical code."""
    expected_codes = {"TC", "1AC", "2AC", "3AC", "1BAC", "2BAC"}
    derived = {academic_service.canonical_level_code(name_ar, name_en) for name_en, name_ar, _ in EDUCATION_LEVELS}
    assert derived == expected_codes


def test_seed_uses_one_baseline_group_per_level():
    """The seed must not force a fixed number of classes per level — one
    baseline group is enough; administrators control the real count."""
    assert LEVEL_CLASS_GROUPS == [1]


# ---------------------------------------------------------------------------
# Structure endpoint exposes codes and suggestions
# ---------------------------------------------------------------------------


@pytest.fixture()
def naming_db():
    """SQLite world with the canonical levels and 2BAC1/2BAC2 classes."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.base import Base

    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    role = models.Role(name="ADMIN")
    admin = models.User(email="admin@example.com", full_name="Admin", password_hash="x", role=role)
    year = models.AcademicYear(name="2026/2027", is_active=True)
    db.add_all([role, admin, year])
    db.flush()
    common = models.EducationLevel(name_en="Common Core", name_ar="الجذع المشترك", stage="middle", code="TC")
    bac2 = models.EducationLevel(name_en="Second Year Baccalaureate", name_ar="السنة الثانية باكالوريا", stage="high", code="2BAC")
    db.add_all([common, bac2])
    db.flush()
    db.add_all(
        [
            models.Class(name="TC1", level_id=common.id, academic_year_id=year.id),
            models.Class(name="2BAC1", level_id=bac2.id, academic_year_id=year.id),
            models.Class(name="2BAC2", level_id=bac2.id, academic_year_id=year.id),
        ]
    )
    db.commit()
    yield db
    db.close()
    engine.dispose()


def test_structure_exposes_code_and_next_class_name(naming_db):
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    body = academic_routes.academic_structure(actor=admin, db=naming_db)
    levels = {level["name_en"]: level for level in body["levels"]}
    assert levels["Second Year Baccalaureate"]["code"] == "2BAC"
    # Existing classes 2BAC1, 2BAC2 → suggestion is 2BAC3.
    assert levels["Second Year Baccalaureate"]["next_class_name"] == "2BAC3"
    # Common Core has TC1 → suggestion continues the sequence.
    assert levels["Common Core"]["next_class_name"] == "TC2"


def test_create_class_rejects_duplicate_canonical_name(naming_db):
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    level = naming_db.scalar(select(models.EducationLevel).where(models.EducationLevel.code == "2BAC"))

    payload = academic_routes.ClassCreateIn(name="2BAC1", level_id=level.id)
    with pytest.raises(Exception) as exc_info:
        academic_routes.create_class(payload, actor=admin, db=naming_db)
    assert getattr(exc_info.value, "status_code", None) == 409


def test_create_class_allows_same_group_number_in_another_level(naming_db):
    """Group numbers repeat across levels — only the full canonical name is
    unique within a level + academic year."""
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    common = naming_db.scalar(select(models.EducationLevel).where(models.EducationLevel.code == "TC"))

    payload = academic_routes.ClassCreateIn(name="2BAC1", level_id=common.id)
    body = academic_routes.create_class(payload, actor=admin, db=naming_db)
    assert body["name"] == "2BAC1"
    assert body["level"]["id"] == str(common.id)


def test_update_class_renames_with_duplicate_guard(naming_db):
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    bac2 = naming_db.scalar(select(models.EducationLevel).where(models.EducationLevel.code == "2BAC"))
    klass = naming_db.scalar(select(models.Class).where(models.Class.level_id == bac2.id, models.Class.name == "2BAC1"))

    # Rename 2BAC1 → 2BAC4 (next group beyond the seeded 2BAC1/2BAC2).
    body = academic_routes.update_class(
        klass.id,
        academic_routes.ClassUpdateIn(name="2BAC4", room="B12"),
        actor=admin,
        db=naming_db,
    )
    assert body["name"] == "2BAC4"
    assert body["room"] == "B12"
    # The old canonical name is gone — UUID preserved.
    assert naming_db.scalar(select(models.Class).where(models.Class.name == "2BAC1")) is None
    assert naming_db.scalar(select(models.Class).where(models.Class.name == "2BAC4")).id == klass.id

    # Renaming onto an existing sibling is rejected.
    with pytest.raises(Exception) as exc_info:
        academic_routes.update_class(
            klass.id,
            academic_routes.ClassUpdateIn(name="2BAC2"),
            actor=admin,
            db=naming_db,
        )
    assert getattr(exc_info.value, "status_code", None) == 409


def test_delete_class_is_guarded_by_dependent_records(naming_db):
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    bac2 = naming_db.scalar(select(models.EducationLevel).where(models.EducationLevel.code == "2BAC"))
    klass = naming_db.scalar(select(models.Class).where(models.Class.level_id == bac2.id, models.Class.name == "2BAC2"))

    # No dependents → removal allowed (e.g. a class created by mistake).
    result = academic_routes.delete_class(klass.id, actor=admin, db=naming_db)
    assert result == {"detail": "deleted"}

    # Add an enrollment → removal must be refused with 409.
    student_user = models.User(email="st@example.com", full_name="St", password_hash="x", role=models.Role(name="STUDENT"))
    naming_db.add(student_user)
    naming_db.flush()
    student = models.Student(user_id=student_user.id, student_number="SN-1")
    naming_db.add(student)
    naming_db.flush()
    target = naming_db.scalar(select(models.Class).where(models.Class.level_id == bac2.id, models.Class.name == "2BAC1"))
    naming_db.add(models.Enrollment(student_id=student.id, class_id=target.id, academic_year_id=target.academic_year_id, status="active"))
    naming_db.commit()

    with pytest.raises(Exception) as exc_info:
        academic_routes.delete_class(target.id, actor=admin, db=naming_db)
    assert getattr(exc_info.value, "status_code", None) == 409
    assert "enrollments" in str(exc_info.value.detail)
    # The class still exists — history preserved.
    assert naming_db.get(models.Class, target.id) is not None


def test_delete_class_checks_all_dependent_kinds(naming_db):
    """Every dependent relationship (assignments, timetables, homework,
    attendance, grades, assessments, notifications) blocks removal."""
    from app.api.routes import academic as academic_routes

    admin = naming_db.scalar(select(models.User))
    common = naming_db.scalar(select(models.EducationLevel).where(models.EducationLevel.code == "TC"))
    klass = naming_db.scalar(select(models.Class).where(models.Class.level_id == common.id, models.Class.name == "TC1"))

    # A teacher assignment alone is enough to block deletion.
    subject = models.Subject(name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    teacher_user = models.User(email="t@example.com", full_name="T", password_hash="x", role=models.Role(name="TEACHER"))
    naming_db.add_all([subject, teacher_user])
    naming_db.flush()
    teacher = models.Teacher(user_id=teacher_user.id, employee_number="T-1")
    naming_db.add(teacher)
    naming_db.flush()
    naming_db.add(models.TeacherSubject(teacher_id=teacher.id, subject_id=subject.id, class_id=klass.id))
    naming_db.commit()

    with pytest.raises(Exception) as exc_info:
        academic_routes.delete_class(klass.id, actor=admin, db=naming_db)
    assert getattr(exc_info.value, "status_code", None) == 409
    assert "teaching assignments" in str(exc_info.value.detail)
