"""Academic access-model regression tests.

Realistic scenario (Phase 17 matrix):

Academic Year 2026/2027
Levels: First Middle School, Second Middle School
Classes: 1A, 1B, 1C (First Middle), 2A, 2B (Second Middle)
Teacher A — assignments: Mathematics/1A, Mathematics/1B, Physics/2A
Students: S1->1A, S2->1B, S3->2A, S4->2B
Parent 1 -> Student 1

Exam A: Mathematics, First Middle, 1A        (class-targeted)
Exam B: Physics, Second Middle, 2A            (class-targeted)
Exam C: Mathematics, public                   (is_public)

Verified visibility:
  S1 sees A + C, not B          S3 sees B (+C), not A
  S2 sees C, not A (class-specific)          S4 sees C, not B
  Parent 1 sees A + C (child S1), never S3's B
  USER sees C only
  Teacher A manages own; Teacher B cannot touch A's content or target 1A
  Admin sees everything

Runs on a real (SQLite) database so the SQLAlchemy criteria in
app/api/services/academic.py are exercised with true query semantics —
the same filters the routes apply server-side.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import app.models as models
from app.api.services import academic as academic_service
from app.api.services import storage as storage_service
from app.db.base import Base


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


def _make_world(db: Session):
    """Build the Phase 17 matrix world; returns a namespace of handles."""
    roles = {}
    for name in ("SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"):
        role = models.Role(name=name)
        db.add(role)
        roles[name] = role
    db.flush()

    def user(role_name, email):
        u = models.User(
            email=email,
            full_name=email.split("@")[0],
            password_hash="x",
            role=roles[role_name],
        )
        db.add(u)
        db.flush()  # assign the PK before it is referenced by profile rows
        return u

    admin_user = user("ADMIN", "admin@test.local")
    plain_user = user("USER", "public@test.local")

    year = models.AcademicYear(name="2026/2027", is_active=True)
    db.add(year)
    level1 = models.EducationLevel(name_en="First Middle School", name_ar="السنة الأولى إعدادي", stage="middle")
    level2 = models.EducationLevel(name_en="Second Middle School", name_ar="السنة الثانية إعدادي", stage="middle")
    db.add_all([level1, level2])
    db.flush()

    def klass(name, level):
        k = models.Class(name=name, level_id=level.id, academic_year_id=year.id)
        db.add(k)
        return k

    c1a, c1b, c1c = klass("1A", level1), klass("1B", level1), klass("1C", level1)
    c2a, c2b = klass("2A", level2), klass("2B", level2)
    db.flush()

    math_subject = models.Subject(name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    physics_subject = models.Subject(name_en="Physics", name_ar="الفيزياء", code="PHY")
    db.add_all([math_subject, physics_subject])
    db.flush()

    teacher_a_user = user("TEACHER", "teachera@test.local")
    teacher_b_user = user("TEACHER", "teacherb@test.local")
    teacher_a = models.Teacher(user_id=teacher_a_user.id, employee_number="T-A", specialization_subject_id=math_subject.id)
    teacher_b = models.Teacher(user_id=teacher_b_user.id, employee_number="T-B", specialization_subject_id=math_subject.id)
    db.add_all([teacher_a, teacher_b])
    db.flush()
    teacher_a_user_id = teacher_a_user.id

    # Teacher A: Math in 1A, 1B + Physics in 2A (multi-level, multi-class).
    for subject, klass in ((math_subject, c1a), (math_subject, c1b), (physics_subject, c2a)):
        db.add(models.TeacherSubject(teacher_id=teacher_a.id, subject_id=subject.id, class_id=klass.id))
    # Teacher B: Physics in 2B only.
    db.add(models.TeacherSubject(teacher_id=teacher_b.id, subject_id=physics_subject.id, class_id=c2b.id))
    db.flush()

    def student(email):
        u = user("STUDENT", email)
        s = models.Student(user_id=u.id, student_number=f"SN-{email}")
        db.add(s)
        return u, s

    s1_user, s1 = student("s1@test.local")
    s2_user, s2 = student("s2@test.local")
    s3_user, s3 = student("s3@test.local")
    s4_user, s4 = student("s4@test.local")
    db.flush()
    for student_row, klass in ((s1, c1a), (s2, c1b), (s3, c2a), (s4, c2b)):
        db.add(models.Enrollment(student_id=student_row.id, class_id=klass.id, academic_year_id=year.id, status="active"))
    db.flush()

    parent1_user = user("PARENT", "parent1@test.local")
    parent1 = models.Parent(user_id=parent1_user.id)
    db.add(parent1)
    db.flush()
    db.execute(
        models.student_parents.insert().values(parent_id=parent1.id, student_id=s1.id, relationship="father")
    )
    db.flush()

    # Content: Exam A (Math/1A targeted), Exam B (Physics/2A targeted), Exam C (public Math).
    exam_a = models.TeacherForm(
        teacher_id=teacher_a.id,
        title="Mathematics Exam A",
        form_type="event",
        event_date=date(2026, 10, 15),
        event_time=None,
        is_published=True,
        is_open=True,
        subject_id=math_subject.id,
        assessment_type="exam",
        term="term1",
        target_class_id=c1a.id,
        is_public=False,
    )
    exam_b = models.TeacherForm(
        teacher_id=teacher_a.id,
        title="Physics Exam B",
        form_type="event",
        event_date=date(2026, 10, 20),
        is_published=True,
        is_open=True,
        subject_id=physics_subject.id,
        assessment_type="exam",
        term="term1",
        target_class_id=c2a.id,
        is_public=False,
    )
    exam_c = models.TeacherForm(
        teacher_id=teacher_a.id,
        title="Public Math Contest",
        form_type="event",
        event_date=date(2026, 11, 1),
        is_published=True,
        is_open=True,
        subject_id=math_subject.id,
        assessment_type="test",
        is_public=True,
    )
    db.add_all([exam_a, exam_b, exam_c])
    db.flush()

    # Material targeted at 1A + a public material.
    material_1a = models.EducationalResource(
        title="Math homework sheet 1A",
        type="homework",
        subject_id=math_subject.id,
        created_by_id=teacher_a_user_id,
        published_at=datetime.now(timezone.utc),
        target_class_id=c1a.id,
        is_public=False,
        filename="sheet-1a.pdf",
        mime_type="application/pdf",
        size_bytes=100,
    )
    material_public = models.EducationalResource(
        title="Reading list",
        type="material",
        created_by_id=teacher_a_user_id,
        published_at=datetime.now(timezone.utc),
        is_public=True,
        filename="reading.pdf",
        mime_type="application/pdf",
        size_bytes=100,
    )
    material_draft = models.EducationalResource(
        title="Draft exam",
        type="exam",
        created_by_id=teacher_a_user_id,
        published_at=None,
        target_class_id=c1a.id,
        is_public=False,
        filename="draft.pdf",
        mime_type="application/pdf",
        size_bytes=100,
    )
    db.add_all([material_1a, material_public, material_draft])
    db.commit()

    import types

    return types.SimpleNamespace(
        roles=roles, year=year, level1=level1, level2=level2,
        c1a=c1a, c1b=c1b, c1c=c1c, c2a=c2a, c2b=c2b,
        math=math_subject, physics=physics_subject,
        teacher_a=teacher_a, teacher_b=teacher_b,
        teacher_a_user=teacher_a_user, teacher_b_user=teacher_b_user,
        admin_user=admin_user, plain_user=plain_user,
        s1=s1, s2=s2, s3=s3, s4=s4,
        s1_user=s1_user, s2_user=s2_user, s3_user=s3_user, s4_user=s4_user,
        parent1=parent1, parent1_user=parent1_user,
        exam_a=exam_a, exam_b=exam_b, exam_c=exam_c,
        material_1a=material_1a, material_public=material_public, material_draft=material_draft,
    )


def _visible_assessment_ids(db: Session, user: models.User) -> set[str]:
    criterion = academic_service.visible_forms_filter(db, user)
    stmt = select(models.TeacherForm).where(models.TeacherForm.assessment_type.isnot(None))
    if criterion is not None:
        stmt = stmt.where(criterion)
    return {str(f.id) for f in db.scalars(stmt).all()}


def _visible_material_ids(db: Session, user: models.User) -> set[str]:
    criterion = academic_service.visible_resources_filter(db, user)
    stmt = select(models.EducationalResource).where(
        models.EducationalResource.deleted_at.is_(None),
        models.EducationalResource.published_at.isnot(None),
    )
    if criterion is not None:
        stmt = stmt.where(criterion)
    return {str(r.id) for r in db.scalars(stmt).all()}


# ---------------------------------------------------------------------------
# 1-5. Teacher with multiple assignments / levels / classes
# ---------------------------------------------------------------------------


def test_teacher_multiple_assignments_same_level_multiple_classes(db):
    world = _make_world(db)
    detail = academic_service.teacher_classes_detail(db, world.teacher_a)
    pairs = {(row["subject"]["id"], row["class"]["id"]) for row in detail}
    assert (str(world.math.id), str(world.c1a.id)) in pairs
    assert (str(world.math.id), str(world.c1b.id)) in pairs
    assert (str(world.physics.id), str(world.c2a.id)) in pairs
    assert len(detail) == 3


def test_teacher_assigned_to_multiple_levels(db):
    world = _make_world(db)
    detail = academic_service.teacher_classes_detail(db, world.teacher_a)
    level_names = {row["level"]["name_en"] for row in detail}
    assert level_names == {"First Middle School", "Second Middle School"}


def test_teacher_cannot_target_unassigned_class(db):
    world = _make_world(db)
    # Teacher A has Math/1A + 1B, Physics/2A — but NOT 2B (Teacher B's class).
    assert academic_service.teacher_can_target(db, world.teacher_a, world.math.id, world.c1a.id)
    assert academic_service.teacher_can_target(db, world.teacher_a, world.physics.id, world.c2a.id)
    assert not academic_service.teacher_can_target(db, world.teacher_a, world.math.id, world.c2b.id)
    # Subject must match the assignment: Physics in 1A is not assigned.
    assert not academic_service.teacher_can_target(db, world.teacher_a, world.physics.id, world.c1a.id)
    # Teacher B cannot target 1A at all.
    assert not academic_service.teacher_can_target(db, world.teacher_b, world.math.id, world.c1a.id)


# ---------------------------------------------------------------------------
# 5-11. Student / parent / USER visibility matrix (Phase 17)
# ---------------------------------------------------------------------------


def test_student_1_sees_exam_a_not_exam_b(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.s1_user)
    assert str(world.exam_a.id) in visible          # 1A student sees 1A exam
    assert str(world.exam_b.id) not in visible       # not the 2A physics exam
    assert str(world.exam_c.id) in visible           # public contest


def test_student_2_wrong_class_does_not_see_class_specific_exam_a(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.s2_user)
    assert str(world.exam_a.id) not in visible       # 1B != 1A
    assert str(world.exam_b.id) not in visible
    assert str(world.exam_c.id) in visible


def test_student_3_sees_exam_b_not_exam_a(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.s3_user)
    assert str(world.exam_b.id) in visible
    assert str(world.exam_a.id) not in visible


def test_student_4_wrong_class_same_level_does_not_see_exam_b(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.s4_user)
    assert str(world.exam_b.id) not in visible       # 2B != 2A
    assert str(world.exam_c.id) in visible


def test_parent_sees_linked_child_content_only(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.parent1_user)
    assert str(world.exam_a.id) in visible           # child S1 is in 1A
    assert str(world.exam_c.id) in visible
    assert str(world.exam_b.id) not in visible        # child not in 2A — S3's exam invisible


def test_plain_user_sees_only_public_content(db):
    world = _make_world(db)
    visible = _visible_assessment_ids(db, world.plain_user)
    assert visible == {str(world.exam_c.id)}

    materials = _visible_material_ids(db, world.plain_user)
    assert materials == {str(world.material_public.id)}


def test_admin_sees_everything(db):
    world = _make_world(db)
    assert _visible_assessment_ids(db, world.admin_user) == {str(w.id) for w in (world.exam_a, world.exam_b, world.exam_c)}
    assert _visible_material_ids(db, world.admin_user) >= {str(world.material_1a.id), str(world.material_public.id)}


def test_teacher_sees_own_content_and_public(db):
    world = _make_world(db)
    # Teacher A owns A, B, C — all visible.
    visible = _visible_assessment_ids(db, world.teacher_a_user)
    assert visible == {str(world.exam_a.id), str(world.exam_b.id), str(world.exam_c.id)}
    # Teacher B sees only the public contest — never A's private content.
    visible_b = _visible_assessment_ids(db, world.teacher_b_user)
    assert visible_b == {str(world.exam_c.id)}


# ---------------------------------------------------------------------------
# 16. Materials obey targeting (incl. drafts never visible to students)
# ---------------------------------------------------------------------------


def test_materials_obey_targeting(db):
    world = _make_world(db)
    s1 = _visible_material_ids(db, world.s1_user)
    assert str(world.material_1a.id) in s1           # 1A homework
    assert str(world.material_draft.id) not in s1    # drafts never visible
    s2 = _visible_material_ids(db, world.s2_user)
    assert str(world.material_1a.id) not in s2      # 1B student doesn't see 1A sheet
    p1 = _visible_material_ids(db, world.parent1_user)
    assert str(world.material_1a.id) in p1           # parent via child S1


# ---------------------------------------------------------------------------
# 18. Notifications obey class targeting
# ---------------------------------------------------------------------------


def test_notification_class_targeting(db):
    world = _make_world(db)
    from app.api.routes.notifications import _visible_notifications

    note = models.Notification(
        type="info", title="2A field trip", body="details", target_class_id=world.c2a.id
    )
    db.add(note)
    db.commit()

    s3_titles = [n.title for n in _visible_notifications(db, world.s3_user)]
    assert "2A field trip" in s3_titles              # 2A student receives it
    s1_titles = [n.title for n in _visible_notifications(db, world.s1_user)]
    assert "2A field trip" not in s1_titles          # 1A student does not
    parent_titles = [n.title for n in _visible_notifications(db, world.parent1_user)]
    assert "2A field trip" not in parent_titles      # parent of S1 does not


# ---------------------------------------------------------------------------
# 19. Public content remains public; class-targeted forms not in public listing
# ---------------------------------------------------------------------------


def test_public_forms_exclude_class_targeted(db):
    world = _make_world(db)
    from datetime import datetime, timezone
    from sqlalchemy import or_

    targeted_form = models.TeacherForm(
        teacher_id=world.teacher_a.id,
        title="1A only competition",
        form_type="competition",
        event_date=date(2026, 12, 1),
        is_published=True,
        is_open=True,
        target_class_id=world.c1a.id,
        is_public=False,
    )
    public_form = models.TeacherForm(
        teacher_id=world.teacher_a.id,
        title="Open competition",
        form_type="competition",
        event_date=date(2026, 12, 2),
        is_published=True,
        is_open=True,
        is_public=True,
    )
    db.add_all([targeted_form, public_form])
    db.commit()

    # Replicates the public.py /forms predicate: only untargeted, published,
    # open, non-assessment forms are listed.
    stmt = (
        select(models.TeacherForm)
        .where(
            models.TeacherForm.is_published.is_(True),
            models.TeacherForm.is_open.is_(True),
            models.TeacherForm.assessment_type.is_(None),
            models.TeacherForm.target_class_id.is_(None),
            or_(
                models.TeacherForm.registration_deadline.is_(None),
                models.TeacherForm.registration_deadline >= datetime.now(timezone.utc),
            ),
        )
    )
    titles = {f.title for f in db.scalars(stmt).all()}
    assert "Open competition" in titles
    assert "1A only competition" not in titles
    # Exams never appear in the public registration listing.
    assert not titles & {"Mathematics Exam A", "Physics Exam B", "Public Math Contest"}


# ---------------------------------------------------------------------------
# Assessment date/time and term persistence
# ---------------------------------------------------------------------------


def test_assessment_metadata_persists(db):
    world = _make_world(db)
    row = db.get(models.TeacherForm, world.exam_a.id)
    assert row.event_date == date(2026, 10, 15)
    assert row.assessment_type == "exam"
    assert row.term == "term1"
    assert row.target_class_id == world.c1a.id
    assert row.is_public is False
    assert row.teacher_id == world.teacher_a.id
    assert row.subject_id == world.math.id


def test_student_placement_single_active_class(db):
    """Placing a student in a new class deactivates the old enrollment —
    placement helpers keep one active class per student."""
    from app.api.routes.academic import place_student, StudentPlacementIn
    world = _make_world(db)
    payload = StudentPlacementIn(student_id=world.s1.id, class_id=world.c1b.id)
    result = place_student(payload, actor=world.admin_user, db=db)
    assert result["class"]["id"] == str(world.c1b.id)
    active = db.scalars(
        select(models.Enrollment).where(models.Enrollment.student_id == world.s1.id, models.Enrollment.status == "active")
    ).all()
    assert len(active) == 1
    assert active[0].class_id == world.c1b.id
    # After transfer, S1 sees 1B content, no longer 1A.
    visible = _visible_assessment_ids(db, world.s1_user)
    assert str(world.exam_a.id) not in visible


# ---------------------------------------------------------------------------
# Private document downloads — the route applies the same visibility rules
# as the material list, and drafts never leak to students.
# ---------------------------------------------------------------------------


def _download(db, row, user, monkeypatch):
    from app.api.routes.materials import download_material

    monkeypatch.setattr(storage_service, "read_document", lambda key: b"%PDF-1.4\nprivate")
    return download_material(row.id, actor=user, db=db)


def _assert_download_denied(db, row, user, monkeypatch):
    with pytest.raises(HTTPException) as exc:
        _download(db, row, user, monkeypatch)
    assert exc.value.status_code == 404


def test_student_in_target_class_can_download_private_material(db, monkeypatch):
    world = _make_world(db)
    response = _download(db, world.material_1a, world.s1_user, monkeypatch)
    assert response.status_code == 200
    assert response.body == b"%PDF-1.4\nprivate"
    assert response.headers["content-disposition"] == 'attachment; filename="sheet-1a.pdf"'
    assert response.headers["cache-control"] == "private, no-store"


def test_student_outside_target_class_cannot_download_private_material(db, monkeypatch):
    world = _make_world(db)
    _assert_download_denied(db, world.material_1a, world.s2_user, monkeypatch)


def test_parent_can_download_linked_child_material(db, monkeypatch):
    world = _make_world(db)
    response = _download(db, world.material_1a, world.parent1_user, monkeypatch)
    assert response.status_code == 200


def test_plain_user_can_download_only_public_material(db, monkeypatch):
    world = _make_world(db)
    _assert_download_denied(db, world.material_1a, world.plain_user, monkeypatch)
    response = _download(db, world.material_public, world.plain_user, monkeypatch)
    assert response.status_code == 200


def test_drafts_are_downloadable_only_by_owner_and_admin(db, monkeypatch):
    world = _make_world(db)
    _assert_download_denied(db, world.material_draft, world.s1_user, monkeypatch)
    _assert_download_denied(db, world.material_draft, world.teacher_b_user, monkeypatch)
    assert _download(db, world.material_draft, world.teacher_a_user, monkeypatch).status_code == 200
    assert _download(db, world.material_draft, world.admin_user, monkeypatch).status_code == 200
