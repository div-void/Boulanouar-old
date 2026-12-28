"""Regression tests for the teacher/student visibility and notification flow,
invitation-based teacher onboarding with class assignments, self-service
student enrollment, class management and institution settings.

Runs on a real (SQLite) database so the SQLAlchemy criteria in
app/api/services and the route handlers are exercised with true query
semantics — the same filters the running server applies. Route functions
are called directly (their dependency arguments passed explicitly), the
same convention as test_academic_access.py.

Covered root causes:
  * teacher_students_list() used to route through students_list(), which is
    capped at the 200 most recent students — an enrolled student beyond that
    window silently disappeared from the teacher's list.
  * assessment notification fan-out keyed its dedup on (type, title) only,
    so two distinct assessments sharing a title suppressed each other's
    notifications.
  * publishing an assessment through the generic PATCH endpoint never
    notified the targeted class.
"""

from __future__ import annotations

import types
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import app.models as models
from app.api.routes import academic as academic_routes
from app.api.routes import auth as auth_routes
from app.api.routes import invitations as invitation_routes
from app.api.routes import public as public_routes
from app.api.routes import teachers as teacher_routes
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


def _make_world(db: Session, *, extra_students: int = 0):
    """Build the academic world and return a namespace of handles.

    extra_students adds filler students enrolled in the teacher's class so
    the total student population can exceed the old 200-row list window.
    """
    roles = {}
    for name in ("SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"):
        role = models.Role(name=name)
        db.add(role)
        roles[name] = role
    db.flush()

    def user(role_name, email):
        u = models.User(email=email, full_name=email.split("@")[0], password_hash="x", role=roles[role_name])
        db.add(u)
        db.flush()
        return u

    year = models.AcademicYear(name="2026/2027", is_active=True)
    old_year = models.AcademicYear(name="2025/2026", is_active=False)
    db.add_all([year, old_year])
    level_middle = models.EducationLevel(name_en="First Middle School", name_ar="السنة الأولى إعدادي", stage="middle")
    level_high = models.EducationLevel(name_en="Second Middle School", name_ar="السنة الثانية إعدادي", stage="middle")
    db.add_all([level_middle, level_high])
    db.flush()

    def klass(name, level, academic_year):
        k = models.Class(name=name, level_id=level.id, academic_year_id=academic_year.id)
        db.add(k)
        return k

    c1a = klass("1A", level_middle, year)
    c1b = klass("1B", level_middle, year)
    c2a = klass("2A", level_high, year)
    c_old = klass("Old-A", level_middle, old_year)
    db.flush()

    eps = models.Subject(name_en="Physical Education / Sports", name_ar="التربية البدنية والرياضية", code="EPS")
    math = models.Subject(name_en="Mathematics", name_ar="الرياضيات", code="MAT")
    db.add_all([eps, math])
    db.flush()

    teacher_user = user("TEACHER", "pe.teacher@example.com")
    teacher = models.Teacher(user_id=teacher_user.id, employee_number="T-PE", specialization_subject_id=eps.id)
    db.add(teacher)
    db.flush()
    # The Physical Education teacher teaches EPS in 1A and 1B.
    for klass_row in (c1a, c1b):
        db.add(models.TeacherSubject(teacher_id=teacher.id, subject_id=eps.id, class_id=klass_row.id))
    db.flush()

    def student(email, klass_row):
        u = user("STUDENT", email)
        s = models.Student(user_id=u.id, student_number=f"SN-{email}")
        db.add(s)
        db.flush()
        db.add(models.Enrollment(student_id=s.id, class_id=klass_row.id, academic_year_id=klass_row.academic_year_id, status="active"))
        return u, s

    s1_user, s1 = student("s1@example.com", c1a)
    s2_user, s2 = student("s2@example.com", c2a)
    db.flush()
    filler = []
    for i in range(extra_students):
        filler.append(student(f"filler{i}@example.com", c1a)[1])
    db.commit()

    return types.SimpleNamespace(
        roles=roles, year=year, old_year=old_year,
        level_middle=level_middle, level_high=level_high,
        c1a=c1a, c1b=c1b, c2a=c2a, c_old=c_old,
        eps=eps, math=math,
        teacher=teacher, teacher_user=teacher_user,
        s1=s1, s2=s2, s1_user=s1_user, s2_user=s2_user, filler=filler,
    )


# ---------------------------------------------------------------------------
# 1. Teacher student visibility — the reported bug
# ---------------------------------------------------------------------------


def test_teacher_sees_enrolled_student_in_assigned_class(db):
    from app.api.services import lists as list_service

    world = _make_world(db)
    rows = list_service.teacher_students_list(db, world.teacher_user)
    ids = {row["id"] for row in rows}
    assert str(world.s1.id) in ids  # enrolled in 1A — the teacher's class
    assert str(world.s2.id) not in ids  # 2A is not assigned to this teacher


def test_teacher_student_survives_beyond_the_old_200_row_window(db):
    """Regression: the old implementation filtered students_list() (LIMIT
    200), so an enrolled student created after the 200 most recent students
    vanished from the teacher's roster."""
    from app.api.services import lists as list_service

    world = _make_world(db, extra_students=210)
    assert len(world.filler) + 2 > 200
    rows = list_service.teacher_students_list(db, world.teacher_user)
    ids = {row["id"] for row in rows}
    assert str(world.s1.id) in ids
    # Every filler is enrolled in the teacher's class 1A — all must appear.
    assert all(str(f.id) in ids for f in world.filler)
    assert str(world.s2.id) not in ids


def test_teacher_with_no_assignments_sees_no_students(db):
    from app.api.services import lists as list_service

    world = _make_world(db)
    other_user = models.User(email="other@example.com", full_name="Other", password_hash="x", role=world.roles["TEACHER"])
    db.add(other_user)
    db.flush()
    db.add(models.Teacher(user_id=other_user.id, employee_number="T-OTHER", specialization_subject_id=None))
    db.commit()
    assert list_service.teacher_students_list(db, other_user) == []


# ---------------------------------------------------------------------------
# 2. Assessment publication notifications
# ---------------------------------------------------------------------------


def _publish_assessment(db, teacher, subject, klass, *, title="EPS exam", published=True):
    form = models.TeacherForm(
        teacher_id=teacher.id,
        title=title,
        description=None,
        form_type="event",
        event_date=date(2026, 11, 10),
        event_time=None,
        location=None,
        registration_deadline=None,
        max_participants=None,
        instructions=None,
        is_published=published,
        is_open=True,
        subject_id=subject.id,
        assessment_type="exam",
        term="term1",
        target_class_id=klass.id,
        is_public=False,
    )
    db.add(form)
    db.flush()
    # Exercise the real fan-out used by the create/publish endpoints.
    teacher_routes._notify_class_of_assessment(db, form)
    db.commit()
    return form


def test_published_assessment_notifies_enrolled_student_only(db):
    world = _make_world(db)
    form = _publish_assessment(db, world.teacher, world.eps, world.c1a)

    from app.api.routes.notifications import _visible_notifications

    s1_titles = [n.title for n in _visible_notifications(db, world.s1_user)]
    assert s1_titles == [form.title]
    s2_titles = [n.title for n in _visible_notifications(db, world.s2_user)]
    assert s2_titles == []  # 2A student — outside the targeted class


def test_draft_assessment_never_notifies(db):
    """A saved draft must stay unpublished: no notification is created."""
    world = _make_world(db)
    _publish_assessment(db, world.teacher, world.eps, world.c1a, published=False)

    from app.api.routes.notifications import _visible_notifications

    assert _visible_notifications(db, world.s1_user) == []


def test_republish_does_not_duplicate_notifications(db):
    world = _make_world(db)
    form = _publish_assessment(db, world.teacher, world.eps, world.c1a)
    # Unpublish then republish through the fan-out.
    form.is_published = False
    db.add(form)
    db.commit()
    form.is_published = True
    db.add(form)
    teacher_routes._notify_class_of_assessment(db, form)
    db.commit()

    rows = db.scalars(
        select(models.Notification).where(
            models.Notification.type == "assessment",
            models.Notification.title == form.title,
            models.Notification.target_class_id == world.c1a.id,
        )
    ).all()
    assert len(rows) == 1


def test_same_title_different_assessments_both_notify(db):
    """Regression: the old dedup key was (type, title) only, so a second
    assessment with the same title suppressed the first's notifications."""
    from app.api.routes.notifications import _visible_notifications

    world = _make_world(db)
    first = _publish_assessment(db, world.teacher, world.eps, world.c1a, title="EPS exam")
    second = _publish_assessment(db, world.teacher, world.eps, world.c1b, title="EPS exam")

    # s1 is in 1A — the first assessment must reach their feed.
    s1_titles = [n.title for n in _visible_notifications(db, world.s1_user)]
    assert s1_titles.count("EPS exam") == 1
    # Both class-targeted rows exist (one per targeted class).
    class_rows = db.scalars(
        select(models.Notification).where(
            models.Notification.type == "assessment",
            models.Notification.target_class_id.isnot(None),
        )
    ).all()
    assert {n.target_class_id for n in class_rows} == {world.c1a.id, world.c1b.id}


def test_publish_via_update_endpoint_notifies(db):
    """The generic PATCH publish path must notify like the publish action."""
    from pydantic import ValidationError

    world = _make_world(db)
    form = models.TeacherForm(
        teacher_id=world.teacher.id,
        title="EPS quiz",
        description=None,
        form_type="event",
        event_date=date(2026, 11, 12),
        event_time=None,
        location=None,
        registration_deadline=None,
        max_participants=None,
        instructions=None,
        is_published=False,
        is_open=True,
        subject_id=world.eps.id,
        assessment_type="quiz",
        term="term1",
        target_class_id=world.c1a.id,
        is_public=False,
    )
    db.add(form)
    db.commit()

    payload = teacher_routes.FormIn(
        title="EPS quiz",
        form_type="event",
        event_date="2026-11-12",
        is_published=True,
        subject_id=world.eps.id,
        target_class_id=world.c1a.id,
    )
    result = teacher_routes.update_form(form.id, payload, actor=world.teacher_user, db=db)
    assert result["is_published"] is True

    from app.api.routes.notifications import _visible_notifications

    assert [n.title for n in _visible_notifications(db, world.s1_user)] == ["EPS quiz"]


def test_create_assessment_endpoint_publishes_and_notifies(db):
    """The create endpoint with is_published=True notifies immediately."""
    world = _make_world(db)
    payload = teacher_routes.AssessmentIn(
        title="EPS test",
        assessment_type="test",
        subject_id=world.eps.id,
        event_date="2026-11-15",
        is_published=True,
        target_class_id=world.c1a.id,
    )
    result = teacher_routes.create_assessment(payload, actor=world.teacher_user, db=db)
    assert result["is_published"] is True

    from app.api.routes.notifications import _visible_notifications

    assert [n.title for n in _visible_notifications(db, world.s1_user)] == ["EPS test"]


# ---------------------------------------------------------------------------
# 3. Invitation onboarding with class assignments
# ---------------------------------------------------------------------------


def _invitation_row(db, *, role="TEACHER"):
    code = "HBI-assigncode"
    db.add(
        models.InvitationCode(
            code_hash=invitation_routes._hash_code(code),
            display_prefix="HBI-assig",
            authorized_role=role,
            status="active",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            created_by_id=uuid.uuid4(),
        )
    )
    db.commit()
    # SQLite returns naive datetimes on read; re-pin the aware expiry so the
    # route's expiry comparison behaves exactly as it does on PostgreSQL.
    row = db.scalar(select(models.InvitationCode).where(models.InvitationCode.code_hash == invitation_routes._hash_code(code)))
    row.expires_at = datetime.now(timezone.utc) + timedelta(days=30)
    db.commit()
    return code


def test_invitation_redeem_creates_validated_assignments(db, otp_codes):
    world = _make_world(db)
    code = _invitation_row(db)

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="New PE Teacher",
        email="new.pe@example.com",
        password="strongpassword1",
        subject_id=world.eps.id,
        level_ids=[world.level_middle.id],
        assignments=[
            invitation_routes.AssignmentRequest(subject_id=world.eps.id, class_id=world.c1a.id),
            invitation_routes.AssignmentRequest(subject_id=world.eps.id, class_id=world.c1b.id),
        ],
    )
    result = _redeem(db, payload)
    assert result.access_token

    new_user = db.scalar(select(models.User).where(models.User.email == "new.pe@example.com"))
    teacher = db.scalar(select(models.Teacher).where(models.Teacher.user_id == new_user.id))
    assert teacher is not None
    assert teacher.specialization_subject_id == world.eps.id
    pairs = {(ts.subject_id, ts.class_id) for ts in db.scalars(select(models.TeacherSubject).where(models.TeacherSubject.teacher_id == teacher.id)).all()}
    assert pairs == {(world.eps.id, world.c1a.id), (world.eps.id, world.c1b.id)}
    # The invitation was consumed exactly once.
    invitation = db.scalar(select(models.InvitationCode).where(models.InvitationCode.code_hash == invitation_routes._hash_code(code)))
    assert invitation.status == "used"
    assert invitation.used_by_id == new_user.id


def test_invitation_redeem_rejects_unknown_class(db, otp_codes):
    world = _make_world(db)
    code = _invitation_row(db)

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Bad Class Teacher",
        email="bad.class@example.com",
        password="strongpassword1",
        assignments=[invitation_routes.AssignmentRequest(class_id=uuid.uuid4())],
    )
    with pytest.raises(Exception) as exc_info:
        invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 404
    assert db.scalar(select(models.User).where(models.User.email == "bad.class@example.com")) is None
    # The invitation was NOT consumed by the failed validation.
    invitation = db.scalar(select(models.InvitationCode).where(models.InvitationCode.code_hash == invitation_routes._hash_code(code)))
    assert invitation.status == "active"
    assert invitation.used_at is None


def test_invitation_redeem_rejects_class_outside_declared_levels(db, otp_codes):
    world = _make_world(db)
    code = _invitation_row(db)

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Wrong Level Teacher",
        email="wrong.level@example.com",
        password="strongpassword1",
        level_ids=[world.level_middle.id],
        assignments=[invitation_routes.AssignmentRequest(class_id=world.c2a.id)],  # Second Middle class
    )
    with pytest.raises(Exception) as exc_info:
        invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert db.scalar(select(models.User).where(models.User.email == "wrong.level@example.com")) is None


def test_invitation_redeem_rejects_class_in_inactive_year(db, otp_codes):
    world = _make_world(db)
    code = _invitation_row(db)

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Old Year Teacher",
        email="old.year@example.com",
        password="strongpassword1",
        level_ids=[world.level_middle.id],
        assignments=[invitation_routes.AssignmentRequest(class_id=world.c_old.id)],
    )
    with pytest.raises(Exception) as exc_info:
        invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert "active academic year" in str(exc_info.value.detail)


def test_invitation_redeem_expands_multiple_subjects_across_classes(db, otp_codes):
    """Step 1 subjects × step 3 classes: each selected subject is assigned
    to every selected class (cross product), all validated server-side."""
    world = _make_world(db)
    from app.api.routes import invitations as inv_module

    code = "HBI-assigncode"
    db.add(
        models.InvitationCode(
            code_hash=inv_module._hash_code(code),
            display_prefix="HBI-assig",
            authorized_role="TEACHER",
            status="active",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            created_by_id=uuid.uuid4(),
        )
    )
    db.commit()

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Multi Subject Teacher",
        email="multi.subject@example.com",
        password="strongpassword1",
        subject_ids=[world.eps.id, world.math.id],
        level_ids=[world.level_middle.id],
        assignments=[
            invitation_routes.AssignmentRequest(class_id=world.c1a.id),
            invitation_routes.AssignmentRequest(class_id=world.c1b.id),
        ],
    )
    result = _redeem(db, payload)
    assert result.access_token

    new_user = db.scalar(select(models.User).where(models.User.email == "multi.subject@example.com"))
    teacher = db.scalar(select(models.Teacher).where(models.Teacher.user_id == new_user.id))
    # First selected subject becomes the specialization.
    assert teacher.specialization_subject_id == world.eps.id
    pairs = {(ts.subject_id, ts.class_id) for ts in db.scalars(select(models.TeacherSubject).where(models.TeacherSubject.teacher_id == teacher.id)).all()}
    assert pairs == {
        (world.eps.id, world.c1a.id),
        (world.eps.id, world.c1b.id),
        (world.math.id, world.c1a.id),
        (world.math.id, world.c1b.id),
    }


def test_invitation_redeem_requires_subject_for_teacher_class_assignment(db, otp_codes):
    """A teacher cannot attach a class without any subject — the assignment
    would be meaningless."""
    world = _make_world(db)
    from app.api.routes import invitations as inv_module

    code = "HBI-assigncode"
    db.add(
        models.InvitationCode(
            code_hash=inv_module._hash_code(code),
            display_prefix="HBI-assig",
            authorized_role="TEACHER",
            status="active",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            created_by_id=uuid.uuid4(),
        )
    )
    db.commit()

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="No Subject Teacher",
        email="no.subject@example.com",
        password="strongpassword1",
        assignments=[invitation_routes.AssignmentRequest(class_id=world.c1a.id)],
    )
    with pytest.raises(Exception) as exc_info:
        invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422


def test_invitation_redeem_rejects_unknown_subject_in_subject_ids(db, otp_codes):
    world = _make_world(db)
    from app.api.routes import invitations as inv_module

    code = "HBI-assigncode"
    db.add(
        models.InvitationCode(
            code_hash=inv_module._hash_code(code),
            display_prefix="HBI-assig",
            authorized_role="TEACHER",
            status="active",
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            created_by_id=uuid.uuid4(),
        )
    )
    db.commit()

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Ghost Subject Teacher",
        email="ghost.subject@example.com",
        password="strongpassword1",
        subject_ids=[uuid.uuid4()],
    )
    with pytest.raises(Exception) as exc_info:
        invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 404


def test_invitation_cannot_escalate_role(db, otp_codes):
    """A redemption attempting to smuggle a role is ignored — the role comes
    from the invitation row only, and admins get no teaching assignments."""
    world = _make_world(db)
    code = _invitation_row(db, role="ADMIN")

    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Sneaky Admin",
        email="sneaky@example.com",
        password="strongpassword1",
        level_ids=[world.level_middle.id],
        assignments=[invitation_routes.AssignmentRequest(class_id=world.c1a.id)],
    )
    result = _redeem(db, payload)
    assert result.access_token
    created = db.scalar(select(models.User).where(models.User.email == "sneaky@example.com"))
    assert created.role.name == "ADMIN"
    assert db.scalar(select(models.Teacher).where(models.Teacher.user_id == created.id)) is None
    assert db.scalar(select(models.Administrator).where(models.Administrator.user_id == created.id)) is not None


def test_invitation_remain_protected_when_otp_verification_fails(db, otp_codes):
    """A failed OTP verification must never consume or reassign the
    invitation — the teacher can request a new code and finish later."""
    world = _make_world(db)
    code = _invitation_row(db)
    payload = invitation_routes.InvitationRedeem(
        code=code,
        full_name="Retry Teacher",
        email="retry@example.com",
        password="strongpassword1",
        subject_ids=[world.eps.id],
        assignments=[invitation_routes.AssignmentRequest(class_id=world.c1a.id)],
    )
    prepared = invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert prepared.status == "otp_required"

    wrong = invitation_routes.redeem_verify_invitation(
        invitation_routes.StaffOnboardingVerify(pending_token=prepared.pending_token, code="000000", password=payload.password),
        request=_FakeRequest(),
        db=db,
    )
    # The endpoint answers with the safe OTP error body, not a token pair.
    assert getattr(wrong, "status_code", None) == 400

    invitation = db.scalar(select(models.InvitationCode).where(models.InvitationCode.code_hash == invitation_routes._hash_code(code)))
    assert invitation.status == "active"
    assert invitation.used_at is None
    assert db.scalar(select(models.User).where(models.User.email == "retry@example.com")) is None

    # A correct code completes the onboarding on the same invitation.
    result = invitation_routes.redeem_verify_invitation(
        invitation_routes.StaffOnboardingVerify(pending_token=prepared.pending_token, code="123456", password=payload.password),
        request=_FakeRequest(),
        db=db,
    )
    assert result.access_token
    invitation = db.scalar(select(models.InvitationCode).where(models.InvitationCode.code_hash == invitation_routes._hash_code(code)))
    assert invitation.status == "used"


# ---------------------------------------------------------------------------
# 4. Student self-registration with class enrollment
# ---------------------------------------------------------------------------


class _FakeRequest:
    client = None


@pytest.fixture()
def otp_codes(monkeypatch):
    """Make OTP generation deterministic and email delivery a no-op so tests
    complete the two-phase (OTP-verified) flows hermetically — never sending
    real emails, even when SMTP credentials are configured in the environment."""
    from app.api.services import email as email_service
    from app.api.services import otp as otp_service

    monkeypatch.setattr(otp_service, "generate_code", lambda: "123456")
    monkeypatch.setattr(email_service, "send_otp_email", lambda *args, **kwargs: "dev-skipped")
    return "123456"


def _redeem(db, payload, code="123456"):
    """Drive the two-phase invitation redemption: phase 1 validates and emails
    the OTP, phase 2 verifies it and creates the account."""
    prepared = invitation_routes.redeem_invitation(payload, request=_FakeRequest(), db=db)
    assert prepared.status == "otp_required"
    return invitation_routes.redeem_verify_invitation(
        invitation_routes.StaffOnboardingVerify(pending_token=prepared.pending_token, code=code, password=payload.password),
        request=_FakeRequest(),
        db=db,
    )


def _register_student(db, payload, code="123456"):
    """Drive the OTP-gated student registration: register validates and emails
    the code; register/verify creates the account + enrollment atomically."""
    import json

    prepared = auth_routes.register(payload, request=_FakeRequest(), db=db)
    body = json.loads(prepared.body) if hasattr(prepared, "body") else prepared
    assert body["status"] == "otp_required"
    return auth_routes.register_verify(
        auth_routes.PendingRegistrationIn(code=code, pending_token=body["pending_token"]),
        request=_FakeRequest(),
        db=db,
    )


def test_student_registration_with_valid_enrollment(db, otp_codes):
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Self Registered",
        email="self.reg@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c1a.id,
    )
    result = _register_student(db, payload)
    assert result.access_token

    user = db.scalar(select(models.User).where(models.User.email == "self.reg@example.com"))
    student = db.scalar(select(models.Student).where(models.Student.user_id == user.id))
    enrollment = db.scalar(select(models.Enrollment).where(models.Enrollment.student_id == student.id, models.Enrollment.status == "active"))
    assert enrollment is not None
    assert enrollment.class_id == world.c1a.id
    assert enrollment.academic_year_id == world.c1a.academic_year_id
    # The account was created with a verified email.
    assert user.email_verified is True


def test_no_account_created_before_email_verification(db, otp_codes):
    """Registering as a student must not create the account until the OTP
    verifies — even with fully valid academic data."""
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Pending Student",
        email="pending@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c1a.id,
    )
    import json

    prepared = auth_routes.register(payload, request=_FakeRequest(), db=db)
    body = json.loads(prepared.body) if hasattr(prepared, "body") else prepared
    assert body["status"] == "otp_required"
    assert db.scalar(select(models.User).where(models.User.email == "pending@example.com")) is None


def test_wrong_otp_does_not_create_account(db, otp_codes):
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Wrong Code Student",
        email="wrong.code@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c1a.id,
    )
    import json

    prepared = auth_routes.register(payload, request=_FakeRequest(), db=db)
    body = json.loads(prepared.body) if hasattr(prepared, "body") else prepared
    response = auth_routes.register_verify(
        auth_routes.PendingRegistrationIn(code="000000", pending_token=body["pending_token"]),
        request=_FakeRequest(),
        db=db,
    )
    assert getattr(response, "status_code", None) == 400
    assert db.scalar(select(models.User).where(models.User.email == "wrong.code@example.com")) is None


def test_student_registration_rejects_mismatched_level_and_class(db):
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Mismatched",
        email="mismatch@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c2a.id,  # belongs to Second Middle
    )
    with pytest.raises(Exception) as exc_info:
        auth_routes.register(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert "does not belong" in str(exc_info.value.detail)


def test_student_registration_rejects_inactive_year_class(db):
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Old Year Student",
        email="old.student@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c_old.id,
    )
    with pytest.raises(Exception) as exc_info:
        auth_routes.register(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert "active academic year" in str(exc_info.value.detail)


def test_newly_enrolled_student_visible_to_assigned_teacher(db, otp_codes):
    """End-to-end: a student who self-registers into the teacher's class must
    appear in the teacher's student list immediately."""
    from app.api.services import lists as list_service

    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Late Enrollee",
        email="late.enrollee@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
        level_id=world.level_middle.id,
        class_id=world.c1a.id,
    )
    _register_student(db, payload)

    new_user = db.scalar(select(models.User).where(models.User.email == "late.enrollee@example.com"))
    rows = list_service.teacher_students_list(db, world.teacher_user)
    assert str(new_user.student.id) in {row["id"] for row in rows}


def test_student_registration_requires_class_enrollment(db, otp_codes):
    """Student registration must create the validated level/class relationship:
    omitting the academic placement is rejected before any code is sent."""
    world = _make_world(db)
    payload = auth_routes.RegisterRequest(
        full_name="Unplaced Student",
        email="unplaced@example.com",
        password="strongpassword1",
        requested_role="STUDENT",
    )
    with pytest.raises(Exception) as exc_info:
        auth_routes.register(payload, request=_FakeRequest(), db=db)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert db.scalar(select(models.User).where(models.User.email == "unplaced@example.com")) is None


# ---------------------------------------------------------------------------
# 5. Class management
# ---------------------------------------------------------------------------


def test_create_class_under_level(db):
    world = _make_world(db)
    admin = models.User(email="admin@example.com", full_name="Admin", password_hash="x", role=world.roles["ADMIN"])
    db.add(admin)
    db.commit()

    payload = academic_routes.ClassCreateIn(name="1C", level_id=world.level_middle.id, room="B12")
    body = academic_routes.create_class(payload, actor=admin, db=db)
    assert body["name"] == "1C"
    assert body["level"]["id"] == str(world.level_middle.id)
    assert body["academic_year"]["id"] == str(world.year.id)


def test_create_class_rejects_duplicate_name_in_same_level_and_year(db):
    world = _make_world(db)
    admin = models.User(email="admin@example.com", full_name="Admin", password_hash="x", role=world.roles["ADMIN"])
    db.add(admin)
    db.commit()

    payload = academic_routes.ClassCreateIn(name="1A", level_id=world.level_middle.id)  # already exists
    with pytest.raises(Exception) as exc_info:
        academic_routes.create_class(payload, actor=admin, db=db)
    assert getattr(exc_info.value, "status_code", None) == 409


def test_create_class_allows_same_name_in_different_level(db):
    world = _make_world(db)
    admin = models.User(email="admin@example.com", full_name="Admin", password_hash="x", role=world.roles["ADMIN"])
    db.add(admin)
    db.commit()

    payload = academic_routes.ClassCreateIn(name="1A", level_id=world.level_high.id)  # same name, other level
    body = academic_routes.create_class(payload, actor=admin, db=db)
    assert body["name"] == "1A"


def test_create_class_requires_admin(db):
    world = _make_world(db)
    payload = academic_routes.ClassCreateIn(name="1Z", level_id=world.level_middle.id)
    with pytest.raises(Exception) as exc_info:
        # The route itself is dependency-guarded; call the dependency first.
        from app.api.deps import require_roles

        from app.models import RoleName

        require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)(world.teacher_user)
    assert getattr(exc_info.value, "status_code", None) == 403


def test_new_class_available_in_structure_immediately(db):
    """A created class must show up in the structure payload used by the
    teacher-assignment and placement pickers."""
    world = _make_world(db)
    admin = models.User(email="admin@example.com", full_name="Admin", password_hash="x", role=world.roles["ADMIN"])
    db.add(admin)
    db.commit()

    created = academic_routes.create_class(
        academic_routes.ClassCreateIn(name="2B", level_id=world.level_high.id), actor=admin, db=db
    )
    structure = academic_routes.academic_structure(actor=admin, db=db)
    assert created["id"] in {c["id"] for c in structure["classes"]}


# ---------------------------------------------------------------------------
# 6. Institution settings
# ---------------------------------------------------------------------------


def test_settings_update_renames_institution(db):
    settings = models.SiteSettings(institution_name="Old Name", tagline="Old tagline", contact_email="old@example.com")
    db.add(settings)
    db.commit()
    admin = models.User(email="admin2@example.com", full_name="Admin", password_hash="x", role=models.Role(name="ADMIN"))
    db.add(admin)
    db.commit()

    result = public_routes.update_settings(
        public_routes.SiteSettingsUpdate(institution_name="ثانوية الحسين بولانوار التأهلية"),
        actor=admin,
        db=db,
    )
    assert result["updated"] == ["institution_name"]
    db.refresh(settings)
    assert settings.institution_name == "ثانوية الحسين بولانوار التأهلية"
    # Unrelated fields are preserved.
    assert settings.tagline == "Old tagline"
    assert settings.contact_email == "old@example.com"


def test_settings_update_forbidden_for_teacher(db):
    settings = models.SiteSettings(institution_name="Old Name", tagline="Old tagline")
    db.add(settings)
    db.commit()
    world = _make_world(db)
    from app.api.deps import require_roles

    from app.models import RoleName

    with pytest.raises(Exception) as exc_info:
        require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)(world.teacher_user)
    assert getattr(exc_info.value, "status_code", None) == 403


def test_registration_options_only_offers_active_year_classes(db):
    world = _make_world(db)
    body = public_routes.registration_options(db=db)
    assert body["academic_year"]["id"] == str(world.year.id)
    class_ids = {c["id"] for c in body["classes"]}
    assert str(world.c1a.id) in class_ids
    assert str(world.c_old.id) not in class_ids  # inactive year excluded
    levels = {level["id"] for level in body["levels"]}
    assert str(world.level_middle.id) in levels
