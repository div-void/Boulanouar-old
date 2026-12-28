"""HTTP-layer contract tests for the academic targeting feature:

* teacher cannot target a class they are not assigned to (403)
* teacher sees their assignments list
* students/parents/users are refused on teacher/admin academic routes
* admin academic-structure routes are admin-only
* class-targeted forms disappear from the public listing

Hermetic: fake DB sessions, no network.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.db.session import get_db
from app.models import RoleName, User


class FakeDB:
    """Minimal session double for the routes under test."""

    def __init__(self):
        self._store: dict = {}
        self.added: list[object] = []

    def scalar(self, stmt):
        return None

    def execute(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def scalars(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def get(self, entity, key):
        return self._store.get((entity, key))

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        return None

    def commit(self):
        return None

    def refresh(self, obj):
        return None

    def delete(self, obj):
        return None

    def rollback(self):
        return None


def _teacher_user_with_class(assigned_class_id=None):
    """Teacher whose TeacherSubject scope is faked via a patched service."""
    tid = uuid.uuid4()
    user_id = uuid.uuid4()
    teacher = SimpleNamespace(
        id=tid,
        user_id=user_id,
        employee_number="T-1",
        specialization_subject_id=None,
        specialization_subject=None,
        forms=[],
        assignments=[],
    )
    user = SimpleNamespace(
        id=user_id,
        email="teacher@test.local",
        full_name="Test Teacher",
        is_active=True,
        role=SimpleNamespace(name="TEACHER"),
        teacher=teacher,
        student=None,
        parent=None,
        last_login_at=None,
    )
    teacher.user_id = user.id
    return user


def _admin_user():
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="admin@test.local",
        full_name="Admin",
        is_active=True,
        role=SimpleNamespace(name="ADMIN"),
        teacher=None,
        student=None,
        parent=None,
        last_login_at=None,
    )


def _student_user():
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="student@test.local",
        full_name="Student",
        is_active=True,
        role=SimpleNamespace(name="STUDENT"),
        teacher=None,
        student=None,
        parent=None,
        last_login_at=None,
    )


@pytest.fixture()
def client(monkeypatch):
    app = main_module.app
    state = {"user": _teacher_user_with_class()}
    fake_db = FakeDB()
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[current_user] = lambda: state["user"]

    def set_user(user):
        state["user"] = user

    with TestClient(app, raise_server_exceptions=False) as test_client:
        test_client.set_user = set_user
        test_client.db = fake_db
        yield test_client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Teacher assignment-scoped targeting
# ---------------------------------------------------------------------------


def test_teacher_cannot_target_unassigned_class(client, monkeypatch):
    from app.api.routes import teachers as teachers_module

    subject = SimpleNamespace(id=uuid.uuid4(), name_en="Physics", name_ar="الفيزياء")
    klass = SimpleNamespace(id=uuid.uuid4(), name="2B")
    monkeypatch.setattr(
        teachers_module.academic_service,
        "teacher_can_target",
        lambda db, teacher, subject_id, class_id: False,
    )
    client.db._store = {}
    client.db._store[(teachers_module.Subject, subject.id)] = subject
    client.db._store[(teachers_module.Class, klass.id)] = klass

    payload = {
        "title": "Physics Exam",
        "assessment_type": "exam",
        "subject_id": str(subject.id),
        "event_date": "2026-10-20",
        "is_published": True,
        "target_class_id": str(klass.id),
    }
    response = client.post("/api/teacher/assessments", json=payload)
    assert response.status_code == 403, response.text
    assert "not assigned" in response.json()["detail"]


def test_teacher_can_target_assigned_class(client, monkeypatch):
    from app.api.routes import teachers as teachers_module

    subject = SimpleNamespace(id=uuid.uuid4(), name_en="Physics", name_ar="الفيزياء")
    klass = SimpleNamespace(id=uuid.uuid4(), name="2B")
    client.db._store = {}
    client.db._store[(teachers_module.Subject, subject.id)] = subject
    client.db._store[(teachers_module.Class, klass.id)] = klass
    # The class check happens through teacher_can_target; put the class in
    # the store so db.get(Class, ...) resolves.
    monkeypatch.setattr(
        teachers_module.academic_service,
        "teacher_can_target",
        lambda db, teacher, subject_id, class_id: True,
    )

    payload = {
        "title": "Physics Exam",
        "assessment_type": "exam",
        "subject_id": str(subject.id),
        "event_date": "2026-10-20",
        "event_time": "10:00",
        "is_published": True,
        "target_class_id": str(klass.id),
    }
    response = client.post("/api/teacher/assessments", json=payload)
    assert response.status_code == 201, response.text
    created = next(obj for obj in client.db.added if isinstance(obj, teachers_module.TeacherForm))
    assert created.target_class_id == klass.id
    assert created.is_public is False
    assert created.event_time == time(10, 0)


def test_teacher_assignments_endpoint(client, monkeypatch):
    from app.api.routes import teachers as teachers_module

    monkeypatch.setattr(
        teachers_module.academic_service,
        "teacher_classes_detail",
        lambda db, teacher: [{"id": "x", "class": {"name": "1A"}}],
    )
    response = client.get("/api/teacher/assignments")
    assert response.status_code == 200
    assert response.json() == [{"id": "x", "class": {"name": "1A"}}]


def test_assignment_endpoints_forbid_student(client):
    client.set_user(_student_user())
    assert client.get("/api/teacher/assignments").status_code == 403
    assert client.get("/api/teacher/assessments").status_code == 403


def test_teacher_endpoints_forbid_plain_user(client):
    user = SimpleNamespace(
        id=uuid.uuid4(),
        email="u@t",
        full_name="U",
        is_active=True,
        role=SimpleNamespace(name="USER"),
        teacher=None,
        student=None,
        last_login_at=None,
    )
    client.set_user(user)
    assert client.get("/api/teacher/assignments").status_code == 403


# ---------------------------------------------------------------------------
# Student / parent academic routes
# ---------------------------------------------------------------------------


def test_student_academic_routes_require_student_role(client):
    client.set_user(_teacher_user_with_class())
    assert client.get("/api/student/assessments").status_code == 403
    assert client.get("/api/student/materials").status_code == 403


def test_parent_routes_require_parent_role(client):
    client.set_user(_student_user())
    assert client.get("/api/parent/dashboard").status_code == 403
    assert client.get("/api/parent/children").status_code == 403
    assert client.get("/api/parent/assessments").status_code == 403
    assert client.get("/api/parent/materials").status_code == 403


# ---------------------------------------------------------------------------
# Admin academic structure routes
# ---------------------------------------------------------------------------


def test_admin_academic_routes_forbid_teacher(client):
    assert client.get("/api/academic/structure").status_code == 403
    assert client.get("/api/academic/assignments").status_code == 403
    assert client.get("/api/academic/people").status_code == 403
    assert client.get("/api/academic/parent-links").status_code == 403
    assert client.post("/api/academic/assignments", json={"teacher_id": str(uuid.uuid4()), "subject_id": str(uuid.uuid4()), "class_id": str(uuid.uuid4())}).status_code == 403
    assert client.post("/api/academic/placements", json={"student_id": str(uuid.uuid4()), "class_id": str(uuid.uuid4())}).status_code == 403
    assert client.post("/api/academic/parent-links", json={"parent_id": str(uuid.uuid4()), "student_id": str(uuid.uuid4())}).status_code == 403


def test_admin_academic_routes_forbid_anonymous():
    app = main_module.app
    with TestClient(app, raise_server_exceptions=False) as anon:
        assert anon.get("/api/academic/structure").status_code == 401
        assert anon.get("/api/academic/assignments").status_code == 401
        assert anon.post("/api/academic/assignments", json={}).status_code == 401


def test_admin_academic_assignments_validation(client, monkeypatch):
    client.set_user(_admin_user())
    teacher_id, subject_id, class_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    from app.api.routes import academic as academic_module

    # Unknown teacher -> 404 before anything else.
    response = client.post(
        "/api/academic/assignments",
        json={"teacher_id": str(teacher_id), "subject_id": str(subject_id), "class_id": str(class_id)},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Teacher not found"


def test_notification_class_target_contract(client, monkeypatch):
    """Class-targeted notification creation validates the class server-side."""
    from app.models import Class, Notification, User

    client.set_user(_admin_user())
    class_id = uuid.uuid4()
    client.db._store = {}

    response = client.post(
        "/api/notifications",
        json={"target_class_id": str(class_id), "title": "2B exam week", "body": "starts Monday"},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Target class not found"

    # Both targets -> 422 (single-target contract preserved).
    response = client.post(
        "/api/notifications",
        json={"target_class_id": str(class_id), "target_role": "STUDENT", "title": "x", "body": "y"},
    )
    assert response.status_code == 422
