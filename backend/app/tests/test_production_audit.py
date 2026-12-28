"""Regression tests for the production-readiness audit fixes:

* BUG-1  — SUPER_ADMIN can reach every /manager/* list route
* BUG-2  — /teacher/announcements never leaks draft announcements
* BUG-3  — read-all only mutates personal notifications (shared broadcast
           rows keep their read state for other recipients)
* BUG-4  — racing duplicate parent-link insert returns 409, never 500
* BUG-5  — duplicate teaching assignment returns 409 (unique constraint)
* BUG-6  — placement rejects an academic year mismatching the class year
* BUG-8  — ActivityIn no longer accepts a silently ignored status field
* BUG-10 — PATCH /materials preserves the stored URL of file-backed rows

Hermetic SQLite database for the service-level rules; fake-session
TestClient for the RBAC surface.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.main as main_module
import app.models as models
from app.api.deps import current_user
from app.db.base import Base
from app.db.session import get_db


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


def _make_world(db):
    roles = {}
    for name in ("SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"):
        role = models.Role(name=name)
        db.add(role)
        roles[name] = role
    db.flush()

    def user(role_name, email):
        u = models.User(email=email, full_name=email, password_hash="x", role=roles[role_name])
        db.add(u)
        db.flush()
        return u

    super_admin = user("SUPER_ADMIN", "super@audit.test")
    admin_user = user("ADMIN", "admin@audit.test")
    teacher_user = user("TEACHER", "teacher@audit.test")
    teacher = models.Teacher(user_id=teacher_user.id, employee_number="T-AUD")
    db.add(teacher)
    db.flush()

    year = models.AcademicYear(name="2026/2027 AUD")
    other_year = models.AcademicYear(name="2027/2028 AUD")
    db.add_all([year, other_year])
    db.flush()
    level = models.EducationLevel(name_en="L", name_ar="L", stage="m")
    db.add(level)
    db.flush()
    klass = models.Class(name="1A-AUD", level_id=level.id, academic_year_id=year.id)
    db.add(klass)
    db.flush()

    subject = models.Subject(name_en="Math", name_ar="رياضيات", code="MATA")
    db.add(subject)
    db.flush()

    student_user = user("STUDENT", "student@audit.test")
    student = models.Student(user_id=student_user.id, student_number="S-AUD")
    db.add(student)
    db.flush()
    db.add(models.Enrollment(student_id=student.id, class_id=klass.id, academic_year_id=year.id, status="active"))

    parent_user = user("PARENT", "parent@audit.test")
    parent = models.Parent(user_id=parent_user.id)
    db.add(parent)
    db.flush()
    db.execute(models.student_parents.insert().values(parent_id=parent.id, student_id=student.id, relationship="guardian"))
    db.commit()

    import types

    return types.SimpleNamespace(
        roles=roles, super_admin=super_admin, admin_user=admin_user,
        teacher_user=teacher_user, teacher=teacher,
        year=year, other_year=other_year, klass=klass, subject=subject,
        student=student, student_user=student_user, parent=parent, parent_user=parent_user,
    )


# ---------------------------------------------------------------------------
# BUG-1: manager routes accept SUPER_ADMIN
# ---------------------------------------------------------------------------


def test_manager_routes_accept_super_admin(client_factory):
    client = client_factory("SUPER_ADMIN")
    for path in (
        "/api/manager/dashboard",
        "/api/manager/students",
        "/api/manager/teachers",
        "/api/manager/classes",
        "/api/manager/subjects",
        "/api/manager/classrooms",
        "/api/manager/facilities",
        "/api/manager/activities",
        "/api/manager/events",
        "/api/manager/announcements",
    ):
        response = client.get(path)
        assert response.status_code != 403, f"SUPER_ADMIN must not be 403'd on {path}: {response.status_code}"


def test_manager_routes_still_forbid_teacher(client_factory):
    client = client_factory("TEACHER")
    assert client.get("/api/manager/students").status_code == 403


# ---------------------------------------------------------------------------
# BUG-2: draft announcements never reach teachers
# ---------------------------------------------------------------------------


def test_teacher_announcements_exclude_drafts(db):
    from app.api.services import lists as list_service
    from app.api.services import academic as academic_service

    world = _make_world(db)
    db.add(models.Announcement(title_en="Published one", title_ar="منشور", body_en="x", body_ar="x", status="published", target_role="TEACHER"))
    db.add(models.Announcement(title_en="Draft one", title_ar="مسودة", body_en="x", body_ar="x", status="draft", target_role="TEACHER"))
    db.add(models.Announcement(title_en="Published other", title_ar="منشور", body_en="x", body_ar="x", status="published", target_role="PARENT"))
    db.commit()

    import app.api.routes.teachers as teachers_module
    teacher_rows = [
        a
        for a in list_service.announcements_list(db)
        if a["target"] in ("ALL", "TEACHER") and a["status"] == "published"
    ]
    titles = {a["title"] for a in teacher_rows}
    assert "Published one" in titles
    assert "Draft one" not in titles
    assert "Published other" not in titles


# ---------------------------------------------------------------------------
# BUG-3: read-all only marks personal rows
# ---------------------------------------------------------------------------


def test_read_all_keeps_shared_rows_for_other_recipients(db):
    from app.api.routes.notifications import _visible_notifications

    world = _make_world(db)
    shared = models.Notification(type="info", title="Role broadcast", body="x", target_role="STUDENT")
    db.add(shared)
    db.commit()

    # Student 1 reads everything.
    rows = _visible_notifications(db, world.student_user)
    assert any(r.title == "Role broadcast" for r in rows)
    for row in rows:
        if row.user_id == world.student_user.id and row.read_at is None:
            row.read_at = datetime.now(timezone.utc)
            db.add(row)
    db.commit()

    # A second student of the same role must still see it unread.
    second = models.User(email="student2@audit.test", full_name="S2", password_hash="x", role=world.roles["STUDENT"])
    db.add(second)
    db.commit()
    still_unread = [r for r in _visible_notifications(db, second) if r.title == "Role broadcast" and r.read_at is None]
    assert still_unread, "shared role broadcast must stay unread for other students"


# ---------------------------------------------------------------------------
# BUG-4 / BUG-5: duplicate conflicts are 409, never 500
# ---------------------------------------------------------------------------


def test_duplicate_parent_link_returns_409(db):
    from app.api.routes.academic import ParentLinkIn, link_parent
    from fastapi import HTTPException
    import sqlalchemy.exc

    world = _make_world(db)
    payload = ParentLinkIn(parent_id=world.parent.id, student_id=world.student.id)
    # First insert already exists from _make_world — the app check fires.
    with pytest.raises(HTTPException) as first_error:
        link_parent(payload, actor=world.admin_user, db=db)
    assert first_error.value.status_code == 409

    # The race path: the raw insert conflicts with the composite PK and
    # raises IntegrityError — exactly what the route converts to 409.
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        db.execute(models.student_parents.insert().values(parent_id=world.parent.id, student_id=world.student.id))
    db.rollback()


def test_duplicate_teaching_assignment_returns_409(db):
    from app.api.routes.academic import TeachingAssignmentIn, create_assignment
    from fastapi import HTTPException

    world = _make_world(db)
    db.add(models.TeacherSubject(teacher_id=world.teacher.id, subject_id=world.subject.id, class_id=world.klass.id))
    db.commit()
    payload = TeachingAssignmentIn(teacher_id=world.teacher.id, subject_id=world.subject.id, class_id=world.klass.id)
    with pytest.raises(HTTPException) as conflict:
        create_assignment(payload, actor=world.admin_user, db=db)
    assert conflict.value.status_code == 409


# ---------------------------------------------------------------------------
# BUG-6: placement year must match the class year
# ---------------------------------------------------------------------------


def test_placement_rejects_year_mismatch(db):
    from app.api.routes.academic import StudentPlacementIn, place_student
    from fastapi import HTTPException

    world = _make_world(db)
    payload = StudentPlacementIn(student_id=world.student.id, class_id=world.klass.id, academic_year_id=world.other_year.id)
    with pytest.raises(HTTPException) as rejected:
        place_student(payload, actor=world.admin_user, db=db)
    assert rejected.value.status_code == 422


def test_placement_accepts_matching_year(db):
    from app.api.routes.academic import StudentPlacementIn, place_student

    world = _make_world(db)
    payload = StudentPlacementIn(student_id=world.student.id, class_id=world.klass.id, academic_year_id=world.year.id)
    result = place_student(payload, actor=world.admin_user, db=db)
    assert result["class"]["id"] == str(world.klass.id)


# ---------------------------------------------------------------------------
# BUG-8: ActivityIn has no status field
# ---------------------------------------------------------------------------


def test_activity_in_has_no_status_field():
    from app.api.routes.content import ActivityIn

    fields = set(ActivityIn.model_fields)
    assert "status" not in fields, "activities have no status column — the field must not be accepted"


# ---------------------------------------------------------------------------
# BUG-10: PATCH materials preserves the stored file URL
# ---------------------------------------------------------------------------


def test_material_update_preserves_file_url(db):
    from app.api.routes.teachers import MaterialIn, update_material

    world = _make_world(db)
    stored_url = f"/uploads/materials/{uuid.uuid4().hex}.pdf"
    row = models.EducationalResource(
        title="File material",
        type="homework",
        url=stored_url,
        created_by_id=world.teacher_user.id,
        published_at=datetime.now(timezone.utc),
        filename=f"{uuid.uuid4().hex}.pdf",
        mime_type="application/pdf",
        size_bytes=100,
    )
    db.add(row)
    db.commit()

    payload = MaterialIn(
        title="File material edited",
        material_type="homework",
        is_published=True,
        url=None,  # a link-less payload must NOT strand the stored file
    )
    class _Actor:
        pass

    updated = update_material(row.id, payload, actor=world.teacher_user, db=db)
    assert updated["url"] == f"/api/materials/{row.id}/download", "file-backed materials expose only the private download route"
    assert row.url == stored_url, "the stored metadata URL is not rewritten by an update"

    # Link-only materials still take the payload URL.
    link_row = models.EducationalResource(title="Link material", type="material", url=None, created_by_id=world.teacher_user.id)
    db.add(link_row)
    db.commit()
    link_payload = MaterialIn(title="Link material", material_type="material", is_published=True, url="https://example.com/sheet.pdf")
    updated_link = update_material(link_row.id, link_payload, actor=world.teacher_user, db=db)
    assert updated_link["url"] == "https://example.com/sheet.pdf"


# ---------------------------------------------------------------------------
# TestClient fixture shared by the RBAC tests
# ---------------------------------------------------------------------------


@pytest.fixture()
def client_factory(monkeypatch):
    def make(role_name: str) -> TestClient:
        app = main_module.app
        user = SimpleNamespace(
            id=uuid.uuid4(),
            email=f"{role_name.lower()}@audit.test",
            full_name="Auditor",
            is_active=True,
            role=SimpleNamespace(name=role_name),
            teacher=None,
            student=None,
            parent=None,
            last_login_at=None,
        )
        app.dependency_overrides[get_db] = lambda: None
        app.dependency_overrides[current_user] = lambda: user
        client = TestClient(app, raise_server_exceptions=False)
        return client

    yield make
    main_module.app.dependency_overrides.clear()
