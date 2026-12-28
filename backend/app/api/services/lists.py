"""List endpoints shared by the admin and manager sections.

Every payload is built from real database rows; an empty database
produces empty lists — no fixture data is ever returned.
"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ACTIVITY_CATEGORY_SLUGS,
    Activity,
    ActivityCategory,
    Announcement,
    Assignment,
    AttendanceRecord,
    AuditLog,
    Class,
    EducationLevel,
    EducationalResource,
    Enrollment,
    Event,
    Grade,
    News,
    Role,
    SiteSettings,
    Student,
    Subject,
    Teacher,
    TeacherSubject,
    User,
)
from app.api.services import academic as academic_service
from app.api.services.common import display_role


def institutions_list(db: Session) -> list[dict]:
    settings_rows = db.scalars(select(SiteSettings)).all()
    if not settings_rows:
        return []
    students = db.scalar(select(func.count(Student.id))) or 0
    teachers = db.scalar(select(func.count(Teacher.id))) or 0
    return [
        {
            "id": str(row.id),
            "name": row.institution_name,
            "city": (row.address or "").split(",")[-1].strip() or "",
            "students": students,
            "teachers": teachers,
            "status": "active",
        }
        for row in settings_rows
    ]


def users_list(db: Session, role_name: str | None = None) -> list[dict]:
    stmt = select(User).join(Role).order_by(User.created_at.desc())
    if role_name:
        stmt = stmt.where(Role.name == role_name)
    return [
        {
            "id": str(u.id),
            "name": u.full_name,
            "email": u.email,
            "role": display_role(u.role.name),
            "status": "active" if u.is_active else "inactive",
        }
        for u in db.scalars(stmt).all()
    ]


def students_list(db: Session) -> list[dict]:
    averages = dict(
        db.execute(select(Grade.student_id, func.avg(Grade.score)).group_by(Grade.student_id)).all()
    )
    attendance = dict(
        db.execute(
            select(AttendanceRecord.student_id, func.count(AttendanceRecord.id))
            .where(AttendanceRecord.status == "present")
            .group_by(AttendanceRecord.student_id)
        ).all()
    )
    totals = dict(
        db.execute(select(AttendanceRecord.student_id, func.count(AttendanceRecord.id)).group_by(AttendanceRecord.student_id)).all()
    )
    rows = (
        db.execute(
            select(Student, User, Class)
            .join(User, Student.user_id == User.id)
            .join(Enrollment, Enrollment.student_id == Student.id, isouter=True)
            .join(Class, Enrollment.class_id == Class.id, isouter=True)
            .order_by(Student.created_at.desc())
            .limit(200)
        ).all()
    )
    result: dict[str, dict] = {}
    for student, user, klass in rows:
        entry = result.get(str(student.id))
        if entry:
            continue
        avg = averages.get(student.id)
        attended = attendance.get(student.id, 0)
        total_records = totals.get(student.id, 0)
        result[str(student.id)] = {
            "id": str(student.id),
            "name": user.full_name if user else student.student_number,
            "class": klass.name if klass else "",
            "average": round(float(avg), 1) if avg is not None else "",
            "attendance": f"{round(attended / total_records * 100)}%" if total_records else "",
            "status": "active",
        }
    return list(result.values())


def teachers_list(db: Session) -> list[dict]:
    rows = db.execute(select(Teacher, User).join(User, Teacher.user_id == User.id).order_by(Teacher.created_at.desc())).all()
    subject_by_teacher: dict = {}
    class_counts: dict = {}
    for subject_name, teacher_id in db.execute(
        select(Subject.name_en, TeacherSubject.teacher_id).join(TeacherSubject, TeacherSubject.subject_id == Subject.id)
    ).all():
        subject_by_teacher.setdefault(teacher_id, subject_name)
    for teacher_id, count in db.execute(
        select(TeacherSubject.teacher_id, func.count(func.distinct(TeacherSubject.class_id))).group_by(TeacherSubject.teacher_id)
    ).all():
        class_counts[teacher_id] = count
    return [
        {
            "id": str(teacher.id),
            "name": user.full_name,
            "email": user.email,
            "subject": subject_by_teacher.get(teacher.id) or "",
            "classes": class_counts.get(teacher.id, 0),
            "status": "active" if user.is_active else "inactive",
        }
        for teacher, user in rows
    ]


def classes_list(db: Session) -> list[dict]:
    student_counts = dict(
        db.execute(select(Enrollment.class_id, func.count(Enrollment.id)).group_by(Enrollment.class_id)).all()
    )
    teacher_names = {
        class_id: name
        for name, class_id in db.execute(
            select(User.full_name, TeacherSubject.class_id).join(Teacher, Teacher.user_id == User.id).join(
                TeacherSubject, TeacherSubject.teacher_id == Teacher.id
            )
        ).all()
    }
    rows = (
        db.execute(select(Class, EducationLevel.name_en).join(EducationLevel, Class.level_id == EducationLevel.id, isouter=True))
        .all()
    )
    return [
        {
            "id": str(klass.id),
            "name": klass.name,
            "level": level or "",
            "students": student_counts.get(klass.id, 0),
            "room": klass.room or "",
            "teacher": teacher_names.get(klass.id, ""),
        }
        for klass, level in rows
    ]


def subjects_list(db: Session) -> list[dict]:
    counts = dict(
        db.execute(
            select(TeacherSubject.subject_id, func.count(func.distinct(TeacherSubject.teacher_id))).group_by(TeacherSubject.subject_id)
        ).all()
    )
    return [
        {"id": str(s.id), "name": s.name_en, "code": s.code or "", "teachers": counts.get(s.id, 0)}
        for s in db.scalars(select(Subject).order_by(Subject.name_en)).all()
    ]


def classrooms_list(db: Session) -> list[dict]:
    rooms = db.scalars(select(Class.room).where(Class.room.isnot(None)).distinct()).all()
    return [
        {"id": room, "name": room, "building": "", "capacity": "", "type": "Classroom", "status": "active"}
        for room in sorted(room for room in rooms if room)
    ]


def facilities_list(_db: Session) -> list[dict]:
    # Facilities are not modelled yet — returns real empties until the feature lands.
    return []


def events_list(db: Session) -> list[dict]:
    return [
        {
            "id": str(row.id),
            "title": row.title_en,
            "category": row.category,
            "date": row.event_date.isoformat(),
            "location": row.location or "",
        }
        for row in db.scalars(select(Event).order_by(Event.event_date.asc()).limit(100)).all()
    ]


def news_list(db: Session) -> list[dict]:
    return [
        {
            "id": str(row.id),
            "title": row.title_en,
            "category": row.category,
            "date": row.created_at.date().isoformat() if row.created_at else "",
            "status": row.status,
        }
        for row in db.scalars(select(News).order_by(News.created_at.desc()).limit(100)).all()
    ]


def announcements_list(db: Session) -> list[dict]:
    return [
        {
            "id": str(row.id),
            "title": row.title_en,
            "target": row.target_role or "ALL",
            "date": row.created_at.date().isoformat() if row.created_at else "",
            "status": row.status,
        }
        for row in db.scalars(select(Announcement).order_by(Announcement.created_at.desc()).limit(100)).all()
    ]


def audit_list(db: Session) -> list[dict]:
    rows = db.execute(
        select(AuditLog, User.email).join(User, AuditLog.user_id == User.id, isouter=True).order_by(AuditLog.created_at.desc()).limit(50)
    ).all()
    return [
        {
            "id": str(log.id),
            "user": email or ("system" if log.user_id is None else str(log.user_id)),
            "action": log.action,
            "resource": log.resource + (f" {log.resource_id}" if log.resource_id else ""),
            "ip": log.ip_address or "-",
            "date": log.created_at.strftime("%Y-%m-%d %H:%M") if log.created_at else "",
        }
        for log, email in rows
    ]


def _activity_slug(category_name: str | None) -> str:
    lowered = (category_name or "").lower()
    for slug, names in ACTIVITY_CATEGORY_SLUGS.items():
        if any(lowered.startswith(name) for name in names):
            return slug
    return "activities"


def activities_list(db: Session, slug: str | None = None) -> dict:
    rows = db.execute(
        select(Activity, ActivityCategory.name_en)
        .join(ActivityCategory, Activity.category_id == ActivityCategory.id, isouter=True)
        .order_by(Activity.created_at.desc())
        .limit(300)
    ).all()
    grouped: dict[str, list[dict]] = {key: [] for key in ACTIVITY_CATEGORY_SLUGS}
    grouped["activities"] = []
    for activity, category_name in rows:
        item = {
            "id": str(activity.id),
            "title": activity.title_en,
            "category": _activity_slug(category_name),
            "date": activity.created_at.date().isoformat() if activity.created_at else "",
            "participants": "",
        }
        grouped.setdefault(item["category"], []).append(item)
    if slug:
        return {slug: grouped.get(slug, [])}
    return grouped


def teacher_classes_list(db: Session, user: User) -> list[dict]:
    """Classes assigned to the current teacher only."""
    teacher = user.teacher
    if not teacher:
        return []
    class_ids = list(
        db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher.id).distinct()).all()
    )
    if not class_ids:
        return []
    return [row for row in classes_list(db) if row["id"] in {str(cid) for cid in class_ids}]


def teacher_students_list(db: Session, user: User) -> list[dict]:
    """Students enrolled in any class assigned to the current teacher.

    Scope is enforced by class ID (never by class name — identically named
    classes across levels would otherwise leak students). Rows are built
    directly from the enrollment join: routing through students_list() would
    cap the candidate set at its 200 most recent students and silently drop
    enrolled students beyond that window.
    """
    teacher = user.teacher
    if not teacher:
        return []
    class_ids = list(
        db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher.id).distinct()).all()
    )
    if not class_ids:
        return []
    rows = (
        db.execute(
            select(Student, User, Class)
            .join(User, Student.user_id == User.id, isouter=True)
            .join(Enrollment, Enrollment.student_id == Student.id)
            .join(Class, Class.id == Enrollment.class_id)
            .where(Enrollment.class_id.in_(class_ids), Enrollment.status == "active")
            .order_by(User.full_name)
        ).all()
    )
    return [
        {
            "id": str(student.id),
            "name": user.full_name if user else student.student_number,
            "class": klass.name if klass else "",
            "status": "active",
        }
        for student, user, klass in rows
    ]


def teacher_assignments_list(db: Session, user: User) -> list[dict]:
    teacher = user.teacher
    if not teacher:
        return []
    rows = db.execute(
        select(Assignment, Class.name, Subject.name_en)
        .join(Class, Assignment.class_id == Class.id)
        .join(Subject, Assignment.subject_id == Subject.id)
        .where(Assignment.teacher_id == teacher.id)
        .order_by(Assignment.due_at.desc())
        .limit(100)
    ).all()
    return [
        {
            "id": str(assignment.id),
            "title": assignment.title,
            "class": class_name,
            "subject": subject_name,
            "due": assignment.due_at.date().isoformat() if assignment.due_at else "",
            "submissions": "",
        }
        for assignment, class_name, subject_name in rows
    ]


def teacher_attendance_list(db: Session, user: User) -> list[dict]:
    from app.models import Attendance

    teacher = user.teacher
    if not teacher:
        return []
    class_ids = list(db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher.id)).all())
    if not class_ids:
        return []
    rows = db.scalars(
        select(Attendance).where(Attendance.class_id.in_(class_ids)).order_by(Attendance.date.desc()).limit(60)
    ).all()
    stats = dict(
        db.execute(
            select(AttendanceRecord.attendance_id, AttendanceRecord.status, func.count(AttendanceRecord.id))
            .where(AttendanceRecord.attendance_id.in_([a.id for a in rows]))
            .group_by(AttendanceRecord.attendance_id, AttendanceRecord.status)
        ).all()
    ) if rows else {}
    result = []
    for attendance in rows:
        present = next((c for (aid, status), c in stats.items() if aid == attendance.id and status == "present"), 0)
        absent = next((c for (aid, status), c in stats.items() if aid == attendance.id and status == "absent"), 0)
        late = next((c for (aid, status), c in stats.items() if aid == attendance.id and status == "late"), 0)
        class_name = db.scalar(select(Class.name).where(Class.id == attendance.class_id)) or ""
        result.append(
            {
                "id": str(attendance.id),
                "class": class_name,
                "date": attendance.date.isoformat(),
                "present": present,
                "absent": absent,
                "late": late,
            }
        )
    return result


def resources_list(db: Session, user: User | None = None) -> list[dict]:
    """Teacher resource library.

    With a user, returns the teacher's own materials plus published,
    non-class-targeted materials from other teachers — never another
    teacher's drafts and never another class's targeted private content.
    """
    stmt = select(EducationalResource).where(EducationalResource.deleted_at.is_(None))
    if user is not None:
        from sqlalchemy import and_, or_

        teacher = user.teacher
        own_part = EducationalResource.created_by_id == user.id
        shared_part = and_(
            EducationalResource.published_at.is_not(None),
            # Class-targeted rows are private to that class unless public.
            or_(EducationalResource.target_class_id.is_(None), EducationalResource.is_public.is_(True)),
        )
        if teacher is not None:
            class_ids = list(
                db.scalars(select(TeacherSubject.class_id).where(TeacherSubject.teacher_id == teacher.id)).all()
            )
            if class_ids:
                shared_part = or_(
                    shared_part,
                    and_(
                        EducationalResource.published_at.is_not(None),
                        EducationalResource.target_class_id.in_(class_ids),
                        EducationalResource.is_public.is_(False),
                    ),
                )
        stmt = stmt.where(or_(own_part, shared_part))
    return [
        {"id": str(r.id), "title": r.title, "type": r.type, "url": academic_service.material_url(r) or ""}
        for r in db.scalars(stmt.order_by(EducationalResource.created_at.desc()).limit(100)).all()
    ]


def student_classes_list(db: Session, user: User) -> list[dict]:
    student = user.student
    if not student:
        return []
    rows = db.execute(
        select(Subject, TeacherSubject)
        .join(TeacherSubject, TeacherSubject.subject_id == Subject.id)
        .join(Enrollment, Enrollment.class_id == TeacherSubject.class_id)
        .where(Enrollment.student_id == student.id, Enrollment.status == "active")
    ).all()
    result: dict[str, dict] = {}
    for subject, ts in rows:
        if subject.code and subject.code in result:
            continue
        teacher_user = db.scalar(select(User).join(Teacher, Teacher.user_id == User.id).where(Teacher.id == ts.teacher_id))
        klass = db.get(Class, ts.class_id)
        result.setdefault(
            subject.code or str(subject.id),
            {
                "id": str(subject.id),
                "subject": subject.name_en,
                "teacher": teacher_user.full_name if teacher_user else "",
                "room": klass.room if klass else "",
                "schedule": "",
            },
        )
    return list(result.values())


def student_grades_list(db: Session, user: User) -> list[dict]:
    student = user.student
    if not student:
        return []
    rows = db.execute(
        select(Grade, Subject.name_en).join(Subject, Grade.subject_id == Subject.id).where(Grade.student_id == student.id)
    ).all()
    return [
        {"id": str(grade.id), "subject": subject, "score": float(grade.score), "max": float(grade.max_score), "term": grade.term}
        for grade, subject in rows
    ]


def student_assignments_list(db: Session, user: User) -> list[dict]:
    student = user.student
    if not student:
        return []
    class_ids = list(db.scalars(select(Enrollment.class_id).where(Enrollment.student_id == student.id)).all())
    if not class_ids:
        return []
    rows = db.execute(
        select(Assignment, Subject.name_en)
        .join(Subject, Assignment.subject_id == Subject.id)
        .where(Assignment.class_id.in_(class_ids))
        .order_by(Assignment.due_at.asc())
        .limit(100)
    ).all()
    now = datetime.now(timezone.utc)
    return [
        {
            "id": str(a.id),
            "title": a.title,
            "subject": subject,
            "due": a.due_at.date().isoformat() if a.due_at else "",
            "status": "pending" if (a.due_at and a.due_at >= now) else "published",
        }
        for a, subject in rows
    ]
