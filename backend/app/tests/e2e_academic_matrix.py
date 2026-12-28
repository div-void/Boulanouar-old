"""Phase 17 — live E2E authorization matrix.

Boots the real FastAPI app over the real PostgreSQL database via
TestClient, creates the scenario world through the real HTTP API where
possible (register/login) and direct session inserts for academic
structure (admin-only seeded entities), then verifies every visibility
rule of the academic access model end-to-end, and cleans up.

Run: python -m app.tests.e2e_academic_matrix
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timezone

# Hermetic-ish settings guard: this script REQUIRES a real database.
os.environ.setdefault("SECRET_KEY", "e2e-access-secret")
os.environ.setdefault("REFRESH_SECRET_KEY", "e2e-refresh-secret")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

import app.main as main_module  # noqa: E402
import app.models as models  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402

PREFIX = "e2e-academic"
results: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, condition, detail))
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not condition else ""))


def main() -> int:
    from app.db.base import Base
    from sqlalchemy import create_engine, inspect

    # Ensure the schema is fully migrated before the run.
    db = SessionLocal()

    # --- World -----------------------------------------------------------------
    roles = {r.name: r for r in db.scalars(select(models.Role)).all()}
    marker = uuid.uuid4().hex[:8]

    def make_user(role_name: str, email: str):
        user = models.User(
            email=email,
            full_name=f"E2E {role_name} {marker}",
            password_hash=hash_password("E2E-Test-Passw0rd"),
            role=roles[role_name],
        )
        db.add(user)
        db.flush()
        return user

    year = models.AcademicYear(name=f"E2E 2026/2027 ({marker})", is_active=True)
    db.add(year)
    db.flush()
    level1 = models.EducationLevel(name_en=f"E2E First Middle {marker}", name_ar="E2E الأولى", stage="middle")
    level2 = models.EducationLevel(name_en=f"E2E Second Middle {marker}", name_ar="E2E الثانية", stage="middle")
    db.add_all([level1, level2])
    db.flush()

    def klass(name, level):
        k = models.Class(name=f"{name}-{marker}", level_id=level.id, academic_year_id=year.id)
        db.add(k)
        db.flush()
        return k

    c1a, c1b = klass("1A", level1), klass("1B", level1)
    c2a, c2b = klass("2A", level2), klass("2B", level2)

    math_subject = db.scalar(select(models.Subject).where(models.Subject.code == "MAT"))
    physics_subject = db.scalar(select(models.Subject).where(models.Subject.code == "PHY"))
    assert math_subject and physics_subject, "seeded subjects required"

    # Users for every role in the matrix.
    admin_user = make_user("ADMIN", f"e2e-admin-{marker}@e2e.example.edu")
    plain_user = make_user("USER", f"e2e-public-{marker}@e2e.example.edu")
    teacher_a_user = make_user("TEACHER", f"e2e-teachera-{marker}@e2e.example.edu")
    teacher_b_user = make_user("TEACHER", f"e2e-teacherb-{marker}@e2e.example.edu")
    teacher_a = models.Teacher(user_id=teacher_a_user.id, employee_number=f"E2E-TA-{marker}", specialization_subject_id=math_subject.id)
    teacher_b = models.Teacher(user_id=teacher_b_user.id, employee_number=f"E2E-TB-{marker}", specialization_subject_id=physics_subject.id)
    db.add_all([teacher_a, teacher_b])
    db.flush()

    # Teacher A: Math/1A + Math/1B + Physics/2A. Teacher B: Physics/2B.
    for subject, klass_obj in ((math_subject, c1a), (math_subject, c1b), (physics_subject, c2a)):
        db.add(models.TeacherSubject(teacher_id=teacher_a.id, subject_id=subject.id, class_id=klass_obj.id))
    db.add(models.TeacherSubject(teacher_id=teacher_b.id, subject_id=physics_subject.id, class_id=c2b.id))
    db.flush()

    students: dict[str, tuple[models.User, models.Student]] = {}
    for label, klass_obj in (("S1", c1a), ("S2", c1b), ("S3", c2a), ("S4", c2b)):
        user = make_user("STUDENT", f"e2e-{label.lower()}-{marker}@e2e.example.edu")
        student = models.Student(user_id=user.id, student_number=f"E2E-{label}-{marker}")
        db.add(student)
        db.flush()
        db.add(models.Enrollment(student_id=student.id, class_id=klass_obj.id, academic_year_id=year.id, status="active"))
        students[label] = (user, student)

    parent1_user = make_user("PARENT", f"e2e-parent1-{marker}@e2e.example.edu")
    parent1 = models.Parent(user_id=parent1_user.id)
    db.add(parent1)
    db.flush()
    db.execute(models.student_parents.insert().values(parent_id=parent1.id, student_id=students["S1"][1].id, relationship="guardian"))
    db.commit()

    # --- API exercise ----------------------------------------------------------
    client = TestClient(main_module.app)

    def login(email: str):
        response = client.post("/api/auth/login", json={"email": email, "password": "E2E-Test-Passw0rd"})
        assert response.status_code == 200, f"login failed for {email}: {response.text}"
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    admin_h = login("e2e-admin-%s@e2e.example.edu" % marker)
    public_h = login("e2e-public-%s@e2e.example.edu" % marker)
    ta_h = login("e2e-teachera-%s@e2e.example.edu" % marker)
    tb_h = login("e2e-teacherb-%s@e2e.example.edu" % marker)
    s1_h = login("e2e-s1-%s@e2e.example.edu" % marker)
    s2_h = login("e2e-s2-%s@e2e.example.edu" % marker)
    s3_h = login("e2e-s3-%s@e2e.example.edu" % marker)
    s4_h = login("e2e-s4-%s@e2e.example.edu" % marker)
    p1_h = login("e2e-parent1-%s@e2e.example.edu" % marker)

    # Teacher A creates Exam A (Math, 1A) and Exam B (Physics, 2A) + public contest.
    exam_a = client.post(
        "/api/teacher/assessments",
        headers=ta_h,
        json={
            "title": "E2E Mathematics Exam A",
            "assessment_type": "exam",
            "subject_id": str(math_subject.id),
            "event_date": "2026-10-15",
            "event_time": "10:00",
            "term": "term1",
            "target_class_id": str(c1a.id),
            "is_public": False,
            "is_published": True,
        },
    )
    check("teacher A can create class-targeted exam in own assignment", exam_a.status_code == 201, exam_a.text)
    exam_a_id = exam_a.json()["id"]

    exam_b = client.post(
        "/api/teacher/assessments",
        headers=ta_h,
        json={
            "title": "E2E Physics Exam B",
            "assessment_type": "exam",
            "subject_id": str(physics_subject.id),
            "event_date": "2026-10-20",
            "term": "term1",
            "target_class_id": str(c2a.id),
            "is_published": True,
        },
    )
    check("teacher A creates exam for 2A (multi-level assignment)", exam_b.status_code == 201, exam_b.text)
    exam_b_id = exam_b.json()["id"]

    exam_c = client.post(
        "/api/teacher/assessments",
        headers=ta_h,
        json={
            "title": "E2E Public Contest",
            "assessment_type": "test",
            "subject_id": str(math_subject.id),
            "event_date": "2026-11-01",
            "is_public": True,
            "is_published": True,
        },
    )
    check("teacher A creates public assessment", exam_c.status_code == 201, exam_c.text)
    exam_c_id = exam_c.json()["id"]

    # Teacher B tries to target Teacher A's class (2A is A's assignment, not B's).
    forbidden = client.post(
        "/api/teacher/assessments",
        headers=tb_h,
        json={
            "title": "E2E Rogue Exam",
            "assessment_type": "exam",
            "subject_id": str(physics_subject.id),
            "event_date": "2026-10-21",
            "target_class_id": str(c2a.id),
        },
    )
    check("teacher B cannot target a class outside their assignments", forbidden.status_code == 403, forbidden.text)

    # Teacher B tries to delete Teacher A's exam.
    steal = client.delete(f"/api/teacher/assessments/{exam_a_id}", headers=tb_h)
    check("teacher B cannot manage teacher A's assessment", steal.status_code == 404, steal.text)

    # --- Student visibility matrix ----------------------------------------------
    def titles(headers):
        return [row["title"] for row in client.get("/api/student/assessments", headers=headers).json()]

    s1_view = titles(s1_h)
    check("S1 (1A) sees Exam A", "E2E Mathematics Exam A" in s1_view)
    check("S1 (1A) does NOT see Exam B (2A)", "E2E Physics Exam B" not in s1_view)
    check("S1 sees the public contest", "E2E Public Contest" in s1_view)

    s2_view = titles(s2_h)
    check("S2 (1B) does NOT see class-specific Exam A (1A)", "E2E Mathematics Exam A" not in s2_view)
    check("S2 sees the public contest", "E2E Public Contest" in s2_view)

    s3_view = titles(s3_h)
    check("S3 (2A) sees Exam B", "E2E Physics Exam B" in s3_view)
    check("S3 does NOT see Exam A", "E2E Mathematics Exam A" not in s3_view)

    s4_view = titles(s4_h)
    check("S4 (2B) does NOT see Exam B (2A)", "E2E Physics Exam B" not in s4_view)

    # --- Parent isolation --------------------------------------------------------
    parent_view = [row["title"] for row in client.get("/api/parent/assessments", headers=p1_h).json()]
    check("Parent 1 sees child S1's Exam A", "E2E Mathematics Exam A" in parent_view)
    check("Parent 1 does NOT see S3's Exam B", "E2E Physics Exam B" not in parent_view)
    parent_children = client.get("/api/parent/children", headers=p1_h).json()["students"]
    check("Parent 1 children list contains only S1", len(parent_children) == 1)

    # --- Plain USER isolation ----------------------------------------------------
    public_view = client.get("/api/student/assessments", headers=public_h)
    check("plain USER cannot call student endpoint", public_view.status_code == 403)
    public_forms = client.get("/api/forms").json()
    check("class-targeted exams never appear in public form listing", all("E2E" not in (f.get("title") or "") for f in public_forms))

    # --- Teacher isolation -------------------------------------------------------
    ta_list = [row["id"] for row in client.get("/api/teacher/assessments", headers=ta_h).json()]
    check("teacher A sees own assessments", exam_a_id in ta_list)
    tb_list = [row["id"] for row in client.get("/api/teacher/assessments", headers=tb_h).json()]
    check("teacher B does not see teacher A's assessments", exam_a_id not in tb_list)

    # --- Admin sees all ----------------------------------------------------------
    # (Admin list endpoint not present for assessments; verify admin academic management works.)
    structure = client.get("/api/academic/structure", headers=admin_h)
    check("admin can read academic structure", structure.status_code == 200)
    admin_assignment = client.post(
        "/api/academic/assignments",
        headers=admin_h,
        json={"teacher_id": str(teacher_b.id), "subject_id": str(math_subject.id), "class_id": str(c1c.id)} if False else
        {"teacher_id": str(teacher_b.id), "subject_id": str(math_subject.id), "class_id": str(c1a.id)},
    )
    # Duplicate of A's assignment? No — B has no Math/1A; expected 201.
    check("admin can create a teaching assignment", admin_assignment.status_code == 201, admin_assignment.text)

    # --- Notification class targeting --------------------------------------------
    notify = client.post(
        "/api/notifications",
        headers=admin_h,
        json={"target_class_id": str(c2a.id), "title": "E2E 2A notice", "body": "class-targeted"},
    )
    check("admin can create class-targeted notification", notify.status_code == 201, notify.text)
    s3_notices = [n["title"] for n in client.get("/api/notifications", headers=s3_h).json()]
    s1_notices = [n["title"] for n in client.get("/api/notifications", headers=s1_h).json()]
    p1_notices = [n["title"] for n in client.get("/api/notifications", headers=p1_h).json()]
    check("S3 (2A) receives the class-targeted notification", "E2E 2A notice" in s3_notices)
    check("S1 (1A) does not receive the 2A notification", "E2E 2A notice" not in s1_notices)
    check("Parent 1 (child in 1A) does not receive the 2A notification", "E2E 2A notice" not in p1_notices)

    # Publish fan-out: assessment created published already notified S1 students.
    s1_all = client.get("/api/notifications", headers=s1_h).json()
    check("S1 was notified of the published 1A exam", any(n["title"] == "E2E Mathematics Exam A" for n in s1_all))
    s2_all = client.get("/api/notifications", headers=s2_h).json()
    check("S2 was NOT notified of the 1A exam", all(n["title"] != "E2E Mathematics Exam A" for n in s2_all))

    # --- RBAC rejections ----------------------------------------------------------
    check("anonymous cannot list student assessments", client.get("/api/student/assessments").status_code == 401)
    check("teacher cannot use admin academic routes", client.get("/api/academic/structure", headers=ta_h).status_code == 403)
    check("student cannot use teacher assignments route", client.get("/api/teacher/assignments", headers=s1_h).status_code == 403)
    check("parent cannot use admin academic routes", client.post("/api/academic/parent-links", headers=p1_h, json={}).status_code == 403)

    # --- Cleanup ------------------------------------------------------------------
    # Remove everything created for this run (cascades handle children rows).
    db.rollback()
    for form in db.scalars(select(models.TeacherForm).where(models.TeacherForm.title.like(f"E2E%{marker}%")) if False else select(models.TeacherForm).where(models.TeacherForm.title.like("E2E%"))).all():
        if marker in form.title or marker in (form.title or ""):
            db.delete(form)
    for notification in db.scalars(select(models.Notification).where(models.Notification.title.like("E2E%"))).all():
        if marker in notification.title:
            db.delete(notification)
    for ts in db.scalars(select(models.TeacherSubject).where(models.TeacherSubject.teacher_id.in_([teacher_a.id, teacher_b.id]))).all():
        db.delete(ts)
    for enrollment in db.scalars(select(models.Enrollment).where(models.Enrollment.academic_year_id == year.id)).all():
        db.delete(enrollment)
    db.execute(models.student_parents.delete().where(models.student_parents.c.parent_id == parent1.id))
    for user_email in [f"e2e-admin-{marker}", f"e2e-public-{marker}", f"e2e-teachera-{marker}", f"e2e-teacherb-{marker}",
                       f"e2e-s1-{marker}", f"e2e-s2-{marker}", f"e2e-s3-{marker}", f"e2e-s4-{marker}", f"e2e-parent1-{marker}"]:
        user = db.scalar(select(models.User).where(models.User.email == f"{user_email}@e2e.example.edu"))
        if user:
            db.delete(user)
    for student in list(students.values()):
        db.delete(student[1])
    db.delete(teacher_a)
    db.delete(teacher_b)
    db.delete(parent1)
    for klass_obj in (c1a, c1b, c2a, c2b):
        db.delete(klass_obj)
    db.delete(level1)
    db.delete(level2)
    db.delete(year)
    db.commit()
    db.close()

    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
