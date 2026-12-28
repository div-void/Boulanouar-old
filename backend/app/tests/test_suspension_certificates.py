"""Regression tests for account suspension (manager/teacher scoping) and the
school certificate request workflow.

Hermetic: in-memory SQLite — no real emails, no network, no OTP side effects.
Protected endpoints are exercised by overriding the `current_user`
dependency (the same mechanism the app's own auth tests use), so the real
`require_roles` / section-scoping logic still runs.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models as models
from app.api.deps import current_user
from app.db.base import Base
from app.db.session import get_db


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()
    engine.dispose()


def _seed(db):
    roles = {}
    for name in ("SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"):
        r = models.Role(name=name)
        db.add(r)
        roles[name] = r
    db.flush()

    def user(role_name, email):
        u = models.User(email=email, full_name=email.split("@")[0], password_hash="x", role=roles[role_name])
        db.add(u)
        db.flush()
        return u

    admin = user("ADMIN", "admin@example.com")
    plain_user = user("USER", "user@example.com")
    teacher_user = user("TEACHER", "teacher@example.com")
    teacher = models.Teacher(user_id=teacher_user.id, employee_number="T-1")
    db.add(teacher)
    db.flush()

    year = models.AcademicYear(name="2026/2027", is_active=True)
    level = models.EducationLevel(name_en="First Middle School", name_ar="السنة الأولى إعدادي", stage="middle", code="1AC", requires_branch=True)
    db.add_all([year, level])
    db.flush()
    branch = models.AcademicBranch(name_en="Sciences", name_ar="العلوم", code="SCI", level_id=level.id)
    subject = models.Subject(name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    db.add_all([branch, subject])
    db.flush()
    klass = models.Class(name="1AC1", level_id=level.id, academic_year_id=year.id, branch_id=branch.id)
    db.add(klass)
    db.flush()

    student_user = user("STUDENT", "student@example.com")
    student = models.Student(user_id=student_user.id, student_number="S-1")
    db.add(student)
    db.flush()
    db.add(models.Enrollment(student_id=student.id, class_id=klass.id, academic_year_id=year.id, status="active"))
    # Teacher assigned to the class.
    db.add(models.TeacherSubject(teacher_id=teacher.id, subject_id=subject.id, class_id=klass.id))
    db.commit()

    import types

    return types.SimpleNamespace(
        admin=admin, plain_user=plain_user, teacher_user=teacher_user, teacher=teacher,
        student_user=student_user, student=student, klass=klass, year=year,
    )


def _client(db):
    import app.main as main_module

    main_module.app.dependency_overrides[get_db] = lambda: db
    # Clear any auth override leaked from a previous test so each test starts
    # unauthenticated and explicitly authenticates as the role under test.
    main_module.app.dependency_overrides.pop(current_user, None)
    return TestClient(main_module.app, raise_server_exceptions=False)


def _authenticate(client, user):
    """Run the request as `user`, so require_roles / scoping logic still runs."""
    client.app.dependency_overrides[current_user] = lambda: user


# ---------------------------------------------------------------------------
# Section 8: Account suspension
# ---------------------------------------------------------------------------


class TestSuspension:
    def test_manager_suspends_ordinary_user(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.admin)
        resp = client.post(f"/api/users/{w.plain_user.id}/suspend", json={"reason": "abuse"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "suspended"
        db.refresh(w.plain_user)
        assert w.plain_user.is_active is False

    def test_manager_suspends_teacher(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.admin)
        resp = client.post(f"/api/users/{w.teacher_user.id}/suspend", json={"reason": "leave"})
        assert resp.status_code == 200, resp.text
        db.refresh(w.teacher_user)
        assert w.teacher_user.is_active is False

    def test_manager_cannot_suspend_student(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.admin)
        resp = client.post(f"/api/users/{w.student_user.id}/suspend", json={"reason": "should fail"})
        assert resp.status_code == 422, resp.text
        db.refresh(w.student_user)
        assert w.student_user.is_active is True

    def test_teacher_suspends_student_in_assigned_section(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.teacher_user)
        resp = client.post(f"/api/student/{w.student.id}/suspend", json={"reason": "behavior"})
        assert resp.status_code == 200, resp.text
        db.refresh(w.student_user)
        assert w.student_user.is_active is False

    def test_teacher_cannot_suspend_student_outside_sections(self, db):
        w = _seed(db)
        other_user = models.User(email="other-student@example.com", full_name="Other", password_hash="x", role=db.scalar(select(models.Role).where(models.Role.name == "STUDENT")))
        db.add(other_user)
        db.flush()
        other_student = models.Student(user_id=other_user.id, student_number="S-2")
        db.add(other_student)
        db.commit()

        client = _client(db)
        _authenticate(client, w.teacher_user)
        resp = client.post(f"/api/student/{other_student.id}/suspend", json={"reason": "nope"})
        assert resp.status_code == 403, resp.text
        db.refresh(other_user)
        assert other_user.is_active is True

    def test_suspended_account_cannot_access_protected_api(self, db):
        from datetime import timedelta

        from app.core.security import create_token

        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.admin)
        client.post(f"/api/users/{w.plain_user.id}/suspend", json={"reason": "abuse"})
        # Issue a real token for the suspended user and clear the override so the
        # genuine is_active check runs: current_user rejects inactive accounts.
        token = create_token(w.plain_user.id, w.plain_user.role.name, timedelta(minutes=30))
        client.app.dependency_overrides.pop(current_user, None)
        resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401, resp.text

    def test_reactivate_restores_access(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.admin)
        client.post(f"/api/users/{w.plain_user.id}/suspend", json={"reason": "abuse"})
        resp = client.post(f"/api/users/{w.plain_user.id}/reactivate", json={})
        assert resp.status_code == 200, resp.text
        db.refresh(w.plain_user)
        assert w.plain_user.is_active is True


# ---------------------------------------------------------------------------
# Section 6: Certificate request lifecycle
# ---------------------------------------------------------------------------


class TestCertificateRequests:
    def test_user_submits_request(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.plain_user)
        resp = client.post(
            "/api/certificate-requests",
            json={
                "full_name": "Certificate User",
                "phone": "+212600000000",
                "place_of_birth": "Casablanca",
                "date_of_birth": "1995-01-01",
                "student_reference": "REF-123",
            },
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        assert body["student_reference"] == "REF-123"

    def test_student_submits_request_with_canonical_reference(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.student_user)
        resp = client.post(
            "/api/certificate-requests",
            json={
                "full_name": "Student User",
                "phone": "+212600000001",
                "place_of_birth": "Casablanca",
                "date_of_birth": "2008-09-01",
            },
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        # The student's canonical number is reused as the reference.
        assert body["student_reference"] == "S-1"

        mine = client.get("/api/certificate-requests/mine")
        assert mine.status_code == 200
        assert any(row["id"] == body["id"] for row in mine.json())

    def test_teacher_cannot_submit_request(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.teacher_user)
        resp = client.post(
            "/api/certificate-requests",
            json={"full_name": "X", "phone": "+212600000000", "place_of_birth": "Y", "date_of_birth": "1995-01-01"},
        )
        assert resp.status_code == 403, resp.text

    def test_admin_reviews_and_approves(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.plain_user)
        req = client.post(
            "/api/certificate-requests",
            json={"full_name": "Cert User", "phone": "+212600000000", "place_of_birth": "Casa", "date_of_birth": "1995-01-01"},
        ).json()

        _authenticate(client, w.admin)
        queue = client.get("/api/certificate-requests")
        assert queue.status_code == 200
        assert any(r["id"] == req["id"] for r in queue.json())

        review = client.post(f"/api/certificate-requests/{req['id']}/review", json={"decision": "approved", "reason": "verified"})
        assert review.status_code == 200, review.text
        assert review.json()["status"] == "approved"
        assert review.json()["reason"] == "verified"

        _authenticate(client, w.plain_user)
        mine = client.get("/api/certificate-requests/mine")
        assert mine.status_code == 200
        assert any(r["status"] == "approved" for r in mine.json())

    def test_admin_rejects_with_reason(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.plain_user)
        req = client.post(
            "/api/certificate-requests",
            json={"full_name": "Cert User", "phone": "+212600000000", "place_of_birth": "Casa", "date_of_birth": "1995-01-01"},
        ).json()

        _authenticate(client, w.admin)
        review = client.post(f"/api/certificate-requests/{req['id']}/review", json={"decision": "rejected", "reason": "invalid reference"})
        assert review.status_code == 200, review.text
        assert review.json()["status"] == "rejected"
        assert review.json()["reason"] == "invalid reference"

    def test_invalid_decision_rejected(self, db):
        w = _seed(db)
        client = _client(db)
        _authenticate(client, w.plain_user)
        req = client.post(
            "/api/certificate-requests",
            json={"full_name": "Cert User", "phone": "+212600000000", "place_of_birth": "Casa", "date_of_birth": "1995-01-01"},
        ).json()

        _authenticate(client, w.admin)
        resp = client.post(f"/api/certificate-requests/{req['id']}/review", json={"decision": "maybe"})
        assert resp.status_code == 422, resp.text

    def test_cannot_review_others_request_data(self, db):
        w = _seed(db)
        client = _client(db)
        # A plain (non-admin) user cannot read the review queue (private data).
        _authenticate(client, w.plain_user)
        resp = client.get("/api/certificate-requests")
        assert resp.status_code == 403, resp.text
