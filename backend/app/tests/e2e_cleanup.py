"""Remove any leftover E2E data from the live database (idempotent)."""

from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "e2e-access-secret")
os.environ.setdefault("REFRESH_SECRET_KEY", "e2e-refresh-secret")

from sqlalchemy import select, text  # noqa: E402

import app.models as models  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


def main() -> None:
    db = SessionLocal()
    try:
        # Notifications first (no FK constraints into them).
        for row in db.scalars(select(models.Notification).where(models.Notification.title.like("E2E%"))).all():
            db.delete(row)
        # Teacher content.
        for form in db.scalars(select(models.TeacherForm).where(models.TeacherForm.title.like("E2E%"))).all():
            db.delete(form)
        for row in db.scalars(select(models.EducationalResource).where(models.EducationalResource.title.like("E2E%"))).all():
            db.delete(row)
        # Teaching assignments of E2E teachers.
        e2e_teachers = db.scalars(select(models.Teacher).where(models.Teacher.employee_number.like("E2E%"))).all()
        for teacher in e2e_teachers:
            for ts in db.scalars(select(models.TeacherSubject).where(models.TeacherSubject.teacher_id == teacher.id)).all():
                db.delete(ts)
        # Parent links + enrollments for E2E students.
        e2e_students = db.scalars(select(models.Student).where(models.Student.student_number.like("E2E%"))).all()
        for student in e2e_students:
            db.execute(models.student_parents.delete().where(models.student_parents.c.student_id == student.id))
            for enrollment in db.scalars(select(models.Enrollment).where(models.Enrollment.student_id == student.id)).all():
                db.delete(enrollment)
        db.commit()

        # Profiles.
        for parent in db.scalars(select(models.Parent).join(models.User, models.Parent.user_id == models.User.id).where(models.User.email.like("e2e-%"))).all():
            db.execute(models.student_parents.delete().where(models.student_parents.c.parent_id == parent.id))
            db.delete(parent)
        for teacher in e2e_teachers:
            db.delete(teacher)
        for student in e2e_students:
            db.delete(student)
        db.commit()

        # Users — audit logs reference them; clear the referencing rows first.
        e2e_user_ids = [u.id for u in db.scalars(select(models.User).where(models.User.email.like("e2e-%"))).all()]
        if e2e_user_ids:
            db.execute(models.AuditLog.__table__.delete().where(models.AuditLog.user_id.in_(e2e_user_ids)))
        for user in db.scalars(select(models.User).where(models.User.email.like("e2e-%"))).all():
            db.delete(user)
        db.commit()

        # Academic structure leftovers (E2E class names are e.g. "1A-<marker>").
        for klass in db.scalars(
            select(models.Class).where(models.Class.name.op("~")(r"^(1A|1B|1C|2A|2B|2B)-[0-9a-f]{8}$"))
        ).all():
            db.delete(klass)
        db.commit()
        for level in db.scalars(select(models.EducationLevel).where(models.EducationLevel.name_en.like("E2E%"))).all():
            db.delete(level)
        db.commit()
        for year in db.scalars(select(models.AcademicYear).where(models.AcademicYear.name.like("E2E%"))).all():
            db.delete(year)
        db.commit()

        counts = {
            "teacher_forms": db.execute(text("select count(*) from teacher_forms where title like 'E2E%'")).scalar(),
            "users": db.execute(text("select count(*) from users where email like 'e2e-%'")).scalar(),
            "years": db.execute(text("select count(*) from academic_years where name like 'E2E%'")).scalar(),
            "classes": db.execute(text("select count(*) from classes where name ~ '^(1A|1B|1C|2A|2B)-[0-9a-f]{8}$'")).scalar(),
            "notifications": db.execute(text("select count(*) from notifications where title like 'E2E%'")).scalar(),
            "students": db.execute(text("select count(*) from students where student_number like 'E2E%'")).scalar(),
            "teachers": db.execute(text("select count(*) from teachers where employee_number like 'E2E%'")).scalar(),
        }
        print("post-cleanup counts (all must be 0):", counts)
        assert all(v == 0 for v in counts.values()), "cleanup incomplete"
        print("cleanup OK")
    finally:
        db.close()


if __name__ == "__main__":
    main()
