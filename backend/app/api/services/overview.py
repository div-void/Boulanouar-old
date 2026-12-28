"""Dashboard overview payloads shared by the admin and manager routers.

All figures are computed from real database rows. An empty database yields
zeroed statistics and empty lists — no fabricated entries are ever added.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, literal_column, or_, select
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
    Enrollment,
    Event,
    Grade,
    Notification,
    RegistrationRequest,
    Role,
    RoleName,
    SiteSettings,
    Student,
    Teacher,
    TeacherSubject,
    Timetable,
    TimetableEntry,
    User,
)

API_VERSION = "1.0.0"
TREND_MONTHS = 12


def _count(db: Session, stmt) -> int:
    return db.scalar(stmt) or 0


def _database_ok(db: Session) -> str:
    """Status key (localized client-side), never a raw English word."""
    try:
        db.execute(select(1))
        return "status.ok"
    except Exception:
        return "status.error"


def admin_overview(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    students = _count(db, select(func.count(Student.id)))
    teachers = _count(db, select(func.count(Teacher.id)))
    classes = _count(db, select(func.count(Class.id)))
    managers = _count(
        db,
        select(func.count(User.id)).join(Role).where(Role.name == RoleName.ADMIN.value),
    )
    institutions = _count(db, select(func.count(SiteSettings.id)))
    active_users = _count(
        db,
        select(func.count(User.id)).where(User.last_login_at >= now - timedelta(days=30)),
    )
    pending_registrations = _count(
        db,
        select(func.count(RegistrationRequest.id)).where(RegistrationRequest.status == "pending"),
    )
    upcoming_events = _count(
        db,
        select(func.count(Event.id)).where(Event.event_date >= now.date()),
    )

    role_counts = dict(
        db.execute(select(Role.name, func.count(User.id)).join(User, User.role_id == Role.id).group_by(Role.name)).all()
    )
    # Role keys (not English labels) so every client can localize them.
    users_by_role = [
        {"label": "roles.STUDENT", "value": role_counts.get(RoleName.STUDENT.value, 0)},
        {"label": "roles.TEACHER", "value": role_counts.get(RoleName.TEACHER.value, 0)},
        {"label": "roles.MANAGER", "value": role_counts.get(RoleName.ADMIN.value, 0)},
        {"label": "roles.GENERAL_ADMIN", "value": role_counts.get(RoleName.SUPER_ADMIN.value, 0)},
        {"label": "roles.PARENT", "value": role_counts.get(RoleName.PARENT.value, 0)},
    ]

    trend = [0] * TREND_MONTHS
    # literal_column keeps 'month' inline in the SQL text. Binding it as a
    # parameter makes SELECT and GROUP BY render different placeholders
    # ($1 vs $2), which PostgreSQL rejects with GroupingError under psycopg3.
    month_trunc_registrations = literal_column("date_trunc('month', registration_requests.created_at)")
    rows = db.execute(
        select(month_trunc_registrations.label("bucket"), func.count(RegistrationRequest.id))
        .where(RegistrationRequest.created_at >= month_start - timedelta(days=30 * (TREND_MONTHS - 1)))
        .group_by(month_trunc_registrations)
    ).all()
    index_of = {}
    for offset in range(TREND_MONTHS):
        bucket = (month_start - timedelta(days=30 * (TREND_MONTHS - 1 - offset))).replace(day=1)
        index_of[bucket.strftime("%Y-%m")] = offset
    for bucket, count in rows:
        key = bucket.strftime("%Y-%m") if bucket else ""
        if key in index_of:
            trend[index_of[key]] = count

    recent_rows = db.scalars(
        select(RegistrationRequest).order_by(RegistrationRequest.created_at.desc()).limit(5)
    ).all()
    recent_registrations = [
        {
            "id": str(row.id),
            "name": row.student_full_name,
            "level": row.desired_level,
            "date": row.created_at.date().isoformat() if row.created_at else "",
            "status": row.status,
        }
        for row in recent_rows
    ]

    activity_rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(6)).all()
    activity = [
        {
            "id": str(row.id),
            "action": row.action,
            "time": row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else "",
        }
        for row in activity_rows
    ]

    return {
        "stats": {
            "institutions": institutions,
            "students": students,
            "teachers": teachers,
            "managers": managers,
            "classes": classes,
            "active_users": active_users,
            "pending_registrations": pending_registrations,
            "upcoming_events": upcoming_events,
        },
        "users_by_role": users_by_role,
        "registrations_trend": trend,
        "recent_registrations": recent_registrations,
        "activity": activity,
        "system": {"database": _database_ok(db), "api_version": API_VERSION},
    }


def manager_overview(db: Session) -> dict:
    now = datetime.now(timezone.utc)

    students = _count(db, select(func.count(Student.id)))
    teachers = _count(db, select(func.count(Teacher.id)))
    classes = _count(db, select(func.count(Class.id)))
    classrooms = _count(db, select(func.count(func.distinct(Class.room))).where(Class.room.isnot(None)))
    upcoming_events = _count(db, select(func.count(Event.id)).where(Event.event_date >= now.date()))

    status_rows = db.execute(select(AttendanceRecord.status, func.count(AttendanceRecord.id)).group_by(AttendanceRecord.status)).all()
    total_records = sum(count for _, count in status_rows) or 1
    present = next((c for s, c in status_rows if s == "present"), 0)
    absent = next((c for s, c in status_rows if s == "absent"), 0)
    late = next((c for s, c in status_rows if s == "late"), 0)
    attendance_rate = round(present / total_records * 100, 1)

    enrollments_by_level = [
        {"label": level_name or "", "value": value}
        for level_name, value in db.execute(
            select(EducationLevel.name_en, func.count(Enrollment.id))
            .join(Class, Class.level_id == EducationLevel.id)
            .join(Enrollment, Enrollment.class_id == Class.id)
            .group_by(EducationLevel.name_en)
        ).all()
    ] or [{"label": "Enrolled", "value": _count(db, select(func.count(Enrollment.id)))}]

    announcements_rows = db.scalars(
        select(Announcement).where(Announcement.status == "published").order_by(Announcement.created_at.desc()).limit(3)
    ).all()
    events_rows = db.scalars(
        select(Event).where(Event.event_date >= now.date()).order_by(Event.event_date.asc()).limit(5)
    ).all()

    return {
        "stats": {
            "students": students,
            "teachers": teachers,
            "classrooms": classrooms,
            "classes": classes,
            "attendance_rate": attendance_rate,
            "upcoming_events": upcoming_events,
            "facilities": 0,
        },
        "enrollments_by_level": enrollments_by_level,
        "attendance_split": [
            {"label": "status.present", "value": round(present / total_records * 100)},
            {"label": "status.absent", "value": round(absent / total_records * 100)},
            {"label": "status.late", "value": round(late / total_records * 100)},
        ],
        "announcements": [
            {
                "id": str(row.id),
                "title_en": row.title_en,
                "title_ar": row.title_ar,
                "date": row.created_at.date().isoformat() if row.created_at else "",
            }
            for row in announcements_rows
        ],
        "events": [
            {
                "id": str(row.id),
                "title_en": row.title_en,
                "title_ar": row.title_ar,
                "date": row.event_date.isoformat(),
                "location": row.location or "",
            }
            for row in events_rows
        ],
    }


def teacher_overview(db: Session, user: User) -> dict:
    today = datetime.now(timezone.utc).strftime("%A")

    teacher = user.teacher
    empty = {
        "classes": [],
        "schedule_today": [],
        "pending_grading": [],
        "stats": {"my_students": 0, "classes": 0, "pending_grading": 0, "avg_grade": 0.0},
    }
    if not teacher:
        return empty

    assignments = db.scalars(select(TeacherSubject).where(TeacherSubject.teacher_id == teacher.id)).all()
    class_ids = sorted({a.class_id for a in assignments})
    subject_by_class = {a.class_id: a.subject.name_en for a in assignments}

    class_rows = db.scalars(select(Class).where(Class.id.in_(class_ids))).all() if class_ids else []
    student_counts = dict(
        db.execute(
            select(Enrollment.class_id, func.count(Enrollment.id))
            .where(Enrollment.class_id.in_(class_ids))
            .group_by(Enrollment.class_id)
        ).all()
    ) if class_ids else {}

    schedule_rows = (
        db.scalars(
            select(TimetableEntry)
            .join(TimetableEntry.timetable)
            .where(TimetableEntry.teacher_id == teacher.id, TimetableEntry.day == today)
            .order_by(TimetableEntry.start_time)
        ).all()
    )

    class_names = dict(db.execute(select(Class.id, Class.name).where(Class.id.in_(class_ids))).all()) if class_ids else {}

    pending_rows = (
        db.scalars(
            select(Assignment)
            .where(Assignment.teacher_id == teacher.id, Assignment.due_at >= datetime.now(timezone.utc))
            .order_by(Assignment.due_at.asc())
            .limit(8)
        ).all()
    )

    avg_grade = db.scalar(select(func.avg(Grade.score)).where(Grade.teacher_id == teacher.id))

    my_students = _count(
        db,
        select(func.count(func.distinct(Enrollment.student_id))).where(Enrollment.class_id.in_(class_ids)),
    ) if class_ids else 0

    return {
        "classes": [
            {
                "id": str(row.id),
                "name": row.name,
                "students": student_counts.get(row.id, 0),
                "room": row.room or "",
                "next": subject_by_class.get(row.id, ""),
            }
            for row in class_rows
        ],
        "schedule_today": [
            {
                "id": str(entry.id),
                "time": f"{entry.start_time.strftime('%H:%M')} – {entry.end_time.strftime('%H:%M')}",
                "subject": entry.subject.name_en,
                "class": entry.subject.name_en and class_names.get(entry.timetable.class_id, "") or "",
                "room": entry.room or "",
            }
            for entry in schedule_rows
        ],
        "pending_grading": [
            {
                "id": str(row.id),
                "title": row.title,
                "class": class_names.get(row.class_id, ""),
                "due": row.due_at.date().isoformat() if row.due_at else "",
                "submitted": 0,
            }
            for row in pending_rows
        ],
        "stats": {
            "my_students": my_students,
            "classes": len(class_ids),
            "pending_grading": len(pending_rows),
            "avg_grade": round(float(avg_grade), 1) if avg_grade is not None else 0.0,
        },
    }


def student_overview(db: Session, user: User) -> dict:
    now = datetime.now(timezone.utc)

    student = user.student
    empty = {
        "average": 0.0,
        "progress": [],
        "schedule_today": [],
        "assignments_due": [],
        "activities": [],
        "notifications": [],
    }
    if not student:
        return empty

    average = db.scalar(select(func.avg(Grade.score)).where(Grade.student_id == student.id))
    # Inline 'month' literal — see admin_overview for the psycopg3 GroupingError rationale.
    month_trunc_grades = literal_column("date_trunc('month', grades.created_at)")
    progress_rows = db.execute(
        select(month_trunc_grades.label("bucket"), func.avg(Grade.score))
        .where(Grade.student_id == student.id)
        .group_by(month_trunc_grades)
        .order_by(month_trunc_grades)
    ).all()
    progress = [round(float(avg), 1) for _, avg in progress_rows][-6:]

    class_ids = list(
        db.scalars(select(Enrollment.class_id).where(Enrollment.student_id == student.id, Enrollment.status == "active")).all()
    )
    schedule_today: list[dict] = []
    if class_ids:
        entries = (
            db.scalars(
                select(TimetableEntry)
                .join(TimetableEntry.timetable)
                .where(Timetable.class_id.in_(class_ids), TimetableEntry.day == now.strftime("%A"))
                .order_by(TimetableEntry.start_time)
            ).all()
        )
        room_by_class = dict(db.execute(select(Class.id, Class.room).where(Class.id.in_(class_ids))).all())
        schedule_today = [
            {
                "id": str(entry.id),
                "time": f"{entry.start_time.strftime('%H:%M')} – {entry.end_time.strftime('%H:%M')}",
                "subject": entry.subject.name_en,
                "room": entry.room or room_by_class.get(entry.timetable.class_id) or "",
            }
            for entry in entries
        ]

    assignments_due: list[dict] = []
    if class_ids:
        assignment_rows = (
            db.scalars(
                select(Assignment)
                .where(Assignment.class_id.in_(class_ids), Assignment.due_at >= now)
                .order_by(Assignment.due_at.asc())
                .limit(6)
            ).all()
        )
        assignments_due = [
            {"id": str(a.id), "title": a.title, "subject": a.subject.name_en, "due": a.due_at.date().isoformat() if a.due_at else ""}
            for a in assignment_rows
        ]

    slug_by_name = {}
    for slug, names in ACTIVITY_CATEGORY_SLUGS.items():
        for name in names:
            slug_by_name[name.lower()] = slug
    activities = [
        {
            "category": next(
                (slug for key, slug in slug_by_name.items() if (name or "").lower().startswith(key)),
                "activities",
            ),
            "title": title,
            "date": created.date().isoformat() if created else "",
        }
        for name, title, created in db.execute(
            select(ActivityCategory.name_en, Activity.title_en, Activity.created_at)
            .join(Activity, Activity.category_id == ActivityCategory.id)
            .order_by(Activity.created_at.desc())
            .limit(4)
        ).all()
    ]

    notification_rows = (
        db.scalars(
            select(Notification)
            .where(
                or_(
                    Notification.user_id == user.id,
                    Notification.target_role == user.role.name,
                    # Class-targeted notifications reach the student through
                    # their active enrollments (same scope as assessments).
                    Notification.target_class_id.in_(class_ids) if class_ids else False,
                )
            )
            .order_by(Notification.created_at.desc())
            .limit(5)
        ).all()
    )
    notifications = [
        {"id": str(n.id), "title": n.title, "body": n.body or "", "read": n.read_at is not None}
        for n in notification_rows
    ]

    return {
        "average": round(float(average), 1) if average is not None else 0.0,
        "progress": progress,
        "schedule_today": schedule_today,
        "assignments_due": assignments_due,
        "activities": activities,
        "notifications": notifications,
    }
