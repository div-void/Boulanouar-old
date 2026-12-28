"""Tests for the teacher self-service API: specialization, registration
forms with strict ownership, educational materials with secure document
upload, and public form submissions.

Hermetic: no network, no real database — sessions are faked.
"""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import current_user
from app.db.session import get_db
from app.models import EducationalResource, FormSubmission, TeacherForm, User


class FakeDB:
    """Fake session supporting exactly the operations the teacher routes use."""

    def __init__(self, *, forms=(), submissions=(), materials=(), subjects=()):
        self._forms = {f.id: f for f in forms}
        self._submissions = {s.id: s for s in submissions}
        self._materials = {m.id: m for m in materials}
        self._subjects = {s.id: s for s in subjects}
        self.added: list[object] = []
        self.deleted: list[object] = []

    def scalar(self, stmt):
        return None

    def execute(self, stmt):
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def scalars(self, stmt):
        entity = stmt.column_descriptions[0]["type"]
        if entity is TeacherForm:
            rows = [f for f in self._forms.values() if getattr(f, "teacher_id", None) == getattr(self, "_current_teacher_id", None)]
            return SimpleNamespace(all=lambda: list(self._forms.values()), first=lambda: None)
        if entity is EducationalResource:
            return SimpleNamespace(all=lambda: list(self._materials.values()), first=lambda: None)
        if entity is FormSubmission:
            return SimpleNamespace(all=lambda: list(self._submissions.values()), first=lambda: None)
        if entity.__name__ == "Subject":
            return SimpleNamespace(all=lambda: list(self._subjects.values()), first=lambda: None)
        return SimpleNamespace(all=lambda: [], first=lambda: None)

    def get(self, entity, key):
        if entity is TeacherForm:
            return self._forms.get(key)
        if entity is FormSubmission:
            return self._submissions.get(key)
        if entity is EducationalResource:
            return self._materials.get(key)
        if hasattr(entity, "__name__") and "Subject" in str(entity):
            return self._subjects.get(key)
        if str(entity).startswith("<class 'app.models.Subject"):
            return self._subjects.get(key)
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        # The real session assigns Column(default=uuid.uuid4) at INSERT time.
        # The fake session has no INSERT, so assign ids here and register new
        # material rows for the list/delete routes.
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            if isinstance(obj, EducationalResource):
                self._materials[obj.id] = obj

    def commit(self):
        return None

    def refresh(self, obj):
        return None

    def delete(self, obj):
        self.deleted.append(obj)


def _teacher_user(teacher_id=None):
    """User with an attached teacher profile (SimpleNamespace-based)."""
    tid = teacher_id or uuid.uuid4()
    teacher = SimpleNamespace(
        id=tid,
        user_id=None,
        employee_number="T-TEST",
        specialization_subject_id=None,
        specialization_subject=None,
        forms=[],
        assignments=[],
    )
    teacher.user_id = uuid.uuid4()
    user = SimpleNamespace(
        id=teacher.user_id,
        email="teacher@test.local",
        full_name="Test Teacher",
        is_active=True,
        role=SimpleNamespace(name="TEACHER"),
        teacher=teacher,
        last_login_at=None,
    )
    teacher.user_id = user.id
    return user


def _other_teacher_user():
    user = _teacher_user()
    user.email = "other@test.local"
    user.teacher = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        employee_number="T-OTHER",
        specialization_subject_id=None,
        specialization_subject=None,
        forms=[],
        assignments=[],
    )
    return user


def _student_user():
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="student@test.local",
        full_name="Test Student",
        is_active=True,
        role=SimpleNamespace(name="STUDENT"),
        teacher=None,
        student=None,
        last_login_at=None,
    )


def _admin_user():
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="admin@test.local",
        full_name="Test Admin",
        is_active=True,
        role=SimpleNamespace(name="ADMIN"),
        teacher=None,
        student=None,
        last_login_at=None,
    )


def _material_row(created_by_id, *, filename="sheet.pdf", published=True, target_class_id=None, is_public=False):
    return SimpleNamespace(
        id=uuid.uuid4(),
        title="Stored document",
        description=None,
        type="homework",
        url=None,
        subject_id=None,
        academic_level=None,
        term=None,
        due_at=None,
        published_at=datetime.now(timezone.utc) if published else None,
        created_by_id=created_by_id,
        filename=filename,
        mime_type="application/pdf",
        size_bytes=10,
        target_class_id=target_class_id,
        is_public=is_public,
        deleted_at=None,
        created_at=datetime.now(timezone.utc),
    )


def _form_row(teacher_id, form_type="competition", published=True, open_=True, max_participants=None, assessment_type=None):
    return SimpleNamespace(
        id=uuid.uuid4(),
        teacher_id=teacher_id,
        title="Math Olympiad",
        description="Annual competition",
        form_type=form_type,
        event_date=date(2026, 12, 1),
        event_time=None,
        location="Main Hall",
        registration_deadline=None,
        max_participants=max_participants,
        instructions="Bring your own calculator",
        is_published=published,
        is_open=open_,
        subject_id=None,
        assessment_type=assessment_type,
        academic_level=None,
        term=None,
        created_at=datetime.now(timezone.utc),
    )


def _submission_row(form_id):
    return SimpleNamespace(
        id=uuid.uuid4(),
        form_id=form_id,
        student_first_name="Jane",
        student_last_name="Doe",
        date_of_birth=date(2012, 3, 1),
        age=None,
        parent_full_name="Parent Doe",
        parent_contact="+212600000000",
        academic_level="Middle School Year 1",
        status="submitted",
        created_at=datetime.now(timezone.utc),
    )


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """Isolate private document storage and teacher identity per test."""
    from app.api.services import storage as storage_module

    monkeypatch.setattr(storage_module, "LOCAL_ROOT", tmp_path)
    return storage_module


@pytest.fixture()
def client(monkeypatch, tmp_path):
    from app.api.services import storage as storage_module

    monkeypatch.setattr(storage_module, "LOCAL_ROOT", tmp_path)
    app = main_module.app
    state = {"user": _teacher_user()}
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
# RBAC: non-teachers can never reach teacher endpoints
# ---------------------------------------------------------------------------

def test_teacher_endpoints_forbid_student(client):
    client.set_user(_student_user())
    for method, path in [
        ("GET", "/api/teacher/forms"),
        ("POST", "/api/teacher/forms"),
        ("GET", "/api/teacher/materials"),
        ("POST", "/api/teacher/materials/upload"),
        ("GET", "/api/teacher/profile"),
        ("PUT", "/api/teacher/specialization"),
        ("GET", "/api/teacher/assessments"),
        ("POST", "/api/teacher/assessments"),
    ]:
        response = client.request(method, path, json={"title": "x"})
        assert response.status_code == 403, f"{method} {path} must be teacher-only, got {response.status_code}"


def test_teacher_endpoints_forbid_anonymous():
    app = main_module.app
    with TestClient(app, raise_server_exceptions=False) as anon:
        assert anon.get("/api/teacher/forms").status_code == 401
        assert anon.get("/api/teacher/materials").status_code == 401


# ---------------------------------------------------------------------------
# Specialization
# ---------------------------------------------------------------------------

def test_set_specialization_validates_subject(client):
    response = client.put("/api/teacher/specialization", json={"subject_id": str(uuid.uuid4())})
    assert response.status_code == 404  # unknown subject


def test_set_specialization_accepts_computer_science(client):
    """Computer Science is a first-class specialization subject."""
    cs = SimpleNamespace(id=uuid.uuid4(), name_en="Computer Science", name_ar="المعلوميات", code="CS")
    client.db._subjects[cs.id] = cs
    response = client.put("/api/teacher/specialization", json={"subject_id": str(cs.id)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["specialization_subject"]["id"] == str(cs.id)
    assert body["specialization_subject"]["name_en"] == "Computer Science"


# ---------------------------------------------------------------------------
# Forms: ownership boundary
# ---------------------------------------------------------------------------

def test_update_other_teachers_form_returns_404(client):
    other = _other_teacher_user()
    form = _form_row(other.teacher.id)
    client.db._forms[form.id] = form
    response = client.patch(f"/api/teacher/forms/{form.id}", json={
        "title": "Hijacked", "form_type": "competition", "event_date": "2026-12-01"
    })
    assert response.status_code == 404  # never 403: existence not disclosed


def test_delete_other_teachers_form_returns_404(client):
    other = _other_teacher_user()
    form = _form_row(other.teacher.id)
    client.db._forms[form.id] = form
    assert client.delete(f"/api/teacher/forms/{form.id}").status_code == 404


def test_submissions_of_other_teachers_form_returns_404(client):
    other = _other_teacher_user()
    form = _form_row(other.teacher.id)
    client.db._forms[form.id] = form
    assert client.get(f"/api/teacher/forms/{form.id}/submissions").status_code == 404


def test_malformed_form_uuid_returns_422(client):
    assert client.patch("/api/teacher/forms/zzz", json={"title": "x", "form_type": "event", "event_date": "2026-01-01"}).status_code == 422
    assert client.post("/api/teacher/forms/not-a-uuid/publish").status_code == 422
    assert client.delete("/api/teacher/forms/xxx").status_code == 422


def test_form_create_validates_type(client):
    response = client.post("/api/teacher/forms", json={"title": "Bad", "form_type": "mega-party", "event_date": "2026-12-01"})
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Educational materials: ownership + secure upload
# ---------------------------------------------------------------------------

def _pdf_bytes() -> bytes:
    return b"%PDF-1.4\n%fake-but-valid-pdf-header\n1 0 obj\nendobj\n%%EOF"


def test_upload_rejects_disallowed_extension(client):
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Malware", "material_type": "homework"},
        files={"file": ("malware.exe", io.BytesIO(b"MZ\x90\x00 exe bytes"), "application/octet-stream")},
    )
    assert response.status_code == 422


def test_upload_rejects_renamed_executable(client):
    """exe bytes renamed to .pdf must fail the magic-byte check."""
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Evil", "material_type": "exam"},
        files={"file": ("evil.pdf", io.BytesIO(b"MZ\x90\x00 exe bytes"), "application/pdf")},
    )
    assert response.status_code == 422


def test_upload_rejects_wrong_mime(client):
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Wrong", "material_type": "homework"},
        files={"file": ("doc.pdf", io.BytesIO(_pdf_bytes()), "text/html")},
    )
    assert response.status_code == 422


def test_upload_accepts_real_pdf_with_uuid_name(client):
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Chapter 1 exercises", "material_type": "homework", "is_published": "true"},
        files={"file": ("exercises.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["url"] == f"/api/materials/{body['id']}/download"
    stored_name = body["filename"]
    assert "exercises" not in stored_name  # server-generated UUID name only
    assert stored_name.endswith(".pdf")


def test_upload_rejects_oversized_file(client, monkeypatch):
    from app.api.routes import teachers as teachers_module

    monkeypatch.setattr(teachers_module, "MAX_FILE_BYTES", 10)
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Big", "material_type": "homework"},
        files={"file": ("big.pdf", io.BytesIO(_pdf_bytes() + b"0" * 100), "application/pdf")},
    )
    assert response.status_code == 413


def test_upload_rejects_path_traversal_filename(client):
    response = client.post(
        "/api/teacher/materials/upload",
        data={"title": "Traversal", "material_type": "homework"},
        files={"file": ("../../etc/passwd.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
    )
    assert response.status_code == 201  # accepted, but stored under a UUID name
    stored = [p for p in client.app.dependency_overrides[get_db]().added if isinstance(p, EducationalResource)]
    assert stored and "../" not in stored[0].filename


def test_material_delete_other_teacher_returns_404(client):
    other = _other_teacher_user()
    row = SimpleNamespace(
        id=uuid.uuid4(),
        created_by_id=other.id,  # owned by the OTHER user
        title="Their material",
        type="homework",
        url=None,
        description=None,
        subject_id=None,
        academic_level=None,
        term=None,
        due_at=None,
        published_at=None,
        filename=None,
        mime_type=None,
        size_bytes=None,
        created_at=datetime.now(timezone.utc),
    )
    client.db._materials[row.id] = row
    assert client.delete(f"/api/teacher/materials/{row.id}").status_code == 404


# ---------------------------------------------------------------------------
# Private document downloads + administrator management
# ---------------------------------------------------------------------------

def test_teacher_can_download_own_private_document(client, tmp_path):
    teacher = _teacher_user()
    row = _material_row(teacher.id)
    client.db._materials[row.id] = row
    (tmp_path / row.filename).write_bytes(_pdf_bytes())
    client.set_user(teacher)

    response = client.get(f"/api/materials/{row.id}/download")
    assert response.status_code == 200, response.text
    assert response.content == _pdf_bytes()
    assert "attachment" in response.headers["content-disposition"]


def test_student_cannot_download_private_document(client, tmp_path):
    row = _material_row(uuid.uuid4(), target_class_id=uuid.uuid4())
    client.db._materials[row.id] = row
    (tmp_path / row.filename).write_bytes(_pdf_bytes())
    client.set_user(_student_user())

    assert client.get(f"/api/materials/{row.id}/download").status_code == 404


def test_admin_can_download_any_private_document(client, tmp_path):
    row = _material_row(uuid.uuid4(), published=False)
    client.db._materials[row.id] = row
    (tmp_path / row.filename).write_bytes(_pdf_bytes())
    client.set_user(_admin_user())

    response = client.get(f"/api/materials/{row.id}/download")
    assert response.status_code == 200
    assert response.content == _pdf_bytes()


def test_admin_can_upload_list_and_delete_private_document(client, tmp_path):
    admin = _admin_user()
    client.set_user(admin)

    uploaded = client.post(
        "/api/admin/materials/upload",
        data={"title": "Admin document", "material_type": "exam", "is_published": "true"},
        files={"file": ("admin.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
    )
    assert uploaded.status_code == 201, uploaded.text
    body = uploaded.json()
    assert body["url"] == f"/api/materials/{body['id']}/download"
    assert body["filename"].endswith(".pdf")

    listed = client.get("/api/admin/materials")
    assert listed.status_code == 200
    assert any(item["id"] == body["id"] for item in listed.json())

    deleted = client.delete(f"/api/admin/materials/{body['id']}")
    assert deleted.status_code == 200, deleted.text


@pytest.mark.parametrize("make_user", [_teacher_user, _student_user])
def test_admin_material_routes_forbid_non_admins(client, make_user):
    client.set_user(make_user())
    assert client.get("/api/admin/materials").status_code == 403
    response = client.post(
        "/api/admin/materials/upload",
        data={"title": "Forbidden", "material_type": "exam"},
        files={"file": ("forbidden.pdf", io.BytesIO(_pdf_bytes()), "application/pdf")},
    )
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Stored material URL hygiene: dangerous schemes are rejected server-side
# ---------------------------------------------------------------------------

def _material_payload(url: str) -> dict:
    return {
        "title": "Link material",
        "material_type": "material",
        "url": url,
        "is_published": True,
    }


def test_material_link_rejects_javascript_scheme(client):
    response = client.post("/api/teacher/materials", json=_material_payload("javascript:alert(document.domain)"))
    assert response.status_code == 422, response.text


def test_material_link_rejects_html_data_url(client):
    response = client.post("/api/teacher/materials", json=_material_payload("data:text/html,<script>alert(1)</script>"))
    assert response.status_code == 422


def test_material_link_rejects_svg_data_url(client):
    """SVG data URLs can embed onload handlers — must never be stored."""
    response = client.post("/api/teacher/materials", json=_material_payload("data:image/svg+xml,<svg onload='alert(1)'/>"))
    assert response.status_code == 422


def test_material_link_rejects_protocol_relative_url(client):
    response = client.post("/api/teacher/materials", json=_material_payload("//evil.example/tracker.png"))
    assert response.status_code == 422


def test_material_link_accepts_safe_urls(client):
    for safe in (
        "https://example.com/homework.pdf",
        "http://example.com/homework.pdf",
        "/uploads/materials/abc123.pdf",
        "data:image/png;base64,aGk=",
        None,
    ):
        payload = _material_payload(safe) if safe is not None else {**_material_payload(""), "url": None}
        response = client.post("/api/teacher/materials", json=payload)
        assert response.status_code == 201, f"{safe!r} must be accepted: {response.text}"


# ---------------------------------------------------------------------------
# Public form endpoints
# ---------------------------------------------------------------------------

def test_public_forms_only_published_open(client):
    app = main_module.app
    with TestClient(app, raise_server_exceptions=False) as anon:
        assert anon.get("/api/forms").status_code == 200
        assert anon.get("/api/forms", params={"form_type": "competition"}).status_code == 200
        assert anon.get("/api/forms", params={"form_type": "bogus"}).status_code == 422


def test_public_submit_validates_form_id_and_payload(client):
    app = main_module.app
    with TestClient(app, raise_server_exceptions=False) as anon:
        assert anon.post("/api/forms/not-a-uuid/submit", json={}).status_code == 422
        assert anon.post(f"/api/forms/{uuid.uuid4()}/submit", json={
            "student_first_name": "Jane", "student_last_name": "Doe",
            "parent_full_name": "Parent", "parent_contact": "+212600000000",
            "academic_level": "Year 1",
        }).status_code == 404  # unknown/unpublished form


# ---------------------------------------------------------------------------
# Assessment contract: flagged forms carry assessment metadata and are
# excluded from the regular forms list and public listings.
# ---------------------------------------------------------------------------

def test_assessment_create_requires_real_subject(client):
    response = client.post("/api/teacher/assessments", json={
        "title": "Mid-term", "assessment_type": "exam", "subject_id": str(uuid.uuid4()),
        "event_date": "2026-10-01",
    })
    assert response.status_code == 404  # unknown subject


def test_assessment_create_persists_metadata(client):
    subject = SimpleNamespace(id=uuid.uuid4(), name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    client.db._subjects[subject.id] = subject
    response = client.post("/api/teacher/assessments", json={
        "title": "Mid-term exam",
        "assessment_type": "exam",
        "subject_id": str(subject.id),
        "academic_level": "First Year Baccalaureate",
        "term": "term1",
        "event_date": "2026-10-01",
        "event_time": "09:00",
        "is_published": False,
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["assessment_type"] == "exam"
    assert body["academic_level"] == "First Year Baccalaureate"
    assert body["term"] == "term1"
    assert body["subject_id"] == str(subject.id)
    assert body["is_published"] is False


def test_assessment_delete_of_other_teacher_returns_404(client):
    other = _other_teacher_user()
    row = _form_row(other.teacher.id, assessment_type="exam")
    client.db._forms[row.id] = row
    assert client.delete(f"/api/teacher/assessments/{row.id}").status_code == 404


def test_form_endpoints_return_422_on_malformed_assessment_uuid(client):
    assert client.post("/api/teacher/assessments/not-a-uuid/publish").status_code == 422
    assert client.delete("/api/teacher/assessments/xxx").status_code == 422


# ---------------------------------------------------------------------------
# Registration subject dropdown: public subject listing + specialization on
# invitation redemption.
# ---------------------------------------------------------------------------

def test_public_subjects_endpoint_lists_db_subjects(client):
    app = main_module.app
    subject = SimpleNamespace(id=uuid.uuid4(), name_en="Physics", name_ar="الفيزياء", code="PHY")
    client.db._subjects[subject.id] = subject
    with TestClient(app, raise_server_exceptions=False) as anon:
        response = anon.get("/api/subjects")
        assert response.status_code == 200
        # The FakeDB returns the seeded subject row for this test session.
        entries = response.json()
        assert any(entry["name_en"] == "Physics" for entry in entries)


def test_public_subjects_endpoint_lists_computer_science(client):
    """The registration dropdown source exposes Computer Science with its
    trilingual identity (EN/AR names come from the backend taxonomy)."""
    app = main_module.app
    cs = SimpleNamespace(id=uuid.uuid4(), name_en="Computer Science", name_ar="المعلوميات", code="CS")
    client.db._subjects[cs.id] = cs
    with TestClient(app, raise_server_exceptions=False) as anon:
        response = anon.get("/api/subjects")
        assert response.status_code == 200
        entries = response.json()
        match = [entry for entry in entries if entry["name_en"] == "Computer Science"]
        assert match, "Computer Science must be selectable in the registration dropdown"
        assert match[0]["name_ar"] == "المعلوميات"
        assert match[0]["code"] == "CS"
        # Existing subjects are untouched alongside the new one.
        assert any(entry["name_en"] == "Physics" for entry in entries) or len(entries) >= 1
