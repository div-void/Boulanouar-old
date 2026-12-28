import enum
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class RoleName(str, enum.Enum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"
    TEACHER = "TEACHER"
    STUDENT = "STUDENT"
    PARENT = "PARENT"
    USER = "USER"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base, TimestampMixin):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(40), unique=True)


class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(String(255))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(180))
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Email ownership proven via a purpose-bound OTP. Existing accounts keep
    # True (legacy rows predate verification); only accounts created through
    # a verified flow may act as students/staff.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ---- Two-factor authentication (TOTP) -----------------------------------
    # Secrets are stored only as AEAD ciphertext derived from the platform
    # SECRET_KEY (see core/security.encrypt_secret) — never plaintext.
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Active (verified) TOTP secret ciphertext.
    totp_secret_ciphertext: Mapped[str | None] = mapped_column(String(1024))
    # Pending setup secret ciphertext (not yet verified by a code) + timestamp
    # used to expire abandoned setups.
    totp_pending_secret_ciphertext: Mapped[str | None] = mapped_column(String(1024))
    totp_pending_secret_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    role: Mapped[Role] = relationship()

    student: Mapped["Student | None"] = relationship(back_populates="user", uselist=False)
    parent: Mapped["Parent | None"] = relationship(back_populates="user", uselist=False)
    teacher: Mapped["Teacher | None"] = relationship(back_populates="user", uselist=False)
    administrator: Mapped["Administrator | None"] = relationship(back_populates="user", uselist=False)
    backup_codes: Mapped[list["UserBackupCode"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserBackupCode(Base, TimestampMixin):
    """One-time TOTP recovery codes. Only SHA-256 hashes are stored; each code
    can be used once. Regenerating 2FA recovery codes deletes the old rows.
    """

    __tablename__ = "user_backup_codes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="backup_codes")


class AcademicYear(Base, TimestampMixin):
    __tablename__ = "academic_years"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)


class EducationLevel(Base, TimestampMixin):
    __tablename__ = "education_levels"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120))
    stage: Mapped[str] = mapped_column(String(40))
    # Stable institutional code used to build class names ("2BAC1"). Unique;
    # NULL only for rows created before the backfill (kept nullable so test
    # fixtures and legacy inserts never break).
    code: Mapped[str | None] = mapped_column(String(20), unique=True)
    # When True, every class in this level must carry an academic branch and
    # student enrollment requires an explicit branch choice.
    requires_branch: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class AcademicBranch(Base, TimestampMixin):
    """Configurable academic branch (stream) inside an education level.

    Branches are database-driven reference data managed by administrators:
    parent streams may have sub-branches (e.g. "Sciences" → "Physical
    Sciences"). Display names are localized; identity is always the stable
    UUID/code — never a translated label.
    """

    __tablename__ = "academic_branches"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120))
    # Stable institutional code within the level (unique per level; NULL only
    # for legacy rows).
    code: Mapped[str | None] = mapped_column(String(40))
    level_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("education_levels.id"))
    parent_branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("academic_branches.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    __table_args__ = (
        # Codes repeat across levels ("Sciences" exists in 1BAC and 2BAC) but
        # must be unique inside one level. PostgreSQL treats NULLs as
        # distinct, so legacy code-less rows never collide.
        UniqueConstraint("level_id", "code", name="uq_academic_branches_level_code"),
    )

    level: Mapped[EducationLevel] = relationship()
    parent: Mapped["AcademicBranch | None"] = relationship(remote_side="AcademicBranch.id")


class Class(Base, TimestampMixin):
    __tablename__ = "classes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    level_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("education_levels.id"))
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    room: Mapped[str | None] = mapped_column(String(40))
    # Required when the class's level has requires_branch=True; NULL for
    # levels that do not use branches.
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("academic_branches.id"))

    level: Mapped[EducationLevel] = relationship()
    branch: Mapped[AcademicBranch | None] = relationship()


class Subject(Base, TimestampMixin):
    __tablename__ = "subjects"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120))
    code: Mapped[str | None] = mapped_column(String(40), unique=True)


class Student(Base, TimestampMixin):
    __tablename__ = "students"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    student_number: Mapped[str] = mapped_column(String(40), unique=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    user: Mapped[User | None] = relationship(back_populates="student")

    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="student")


class Parent(Base, TimestampMixin):
    __tablename__ = "parents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    user: Mapped[User | None] = relationship(back_populates="parent")


class Teacher(Base, TimestampMixin):
    __tablename__ = "teachers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    employee_number: Mapped[str | None] = mapped_column(String(40), unique=True)
    # Primary teaching specialization, drawn from the canonical subjects.
    specialization_subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subjects.id"))
    user: Mapped[User | None] = relationship(back_populates="teacher")
    specialization_subject: Mapped[Subject | None] = relationship()

    assignments: Mapped[list["TeacherSubject"]] = relationship(back_populates="teacher")
    forms: Mapped[list["TeacherForm"]] = relationship(back_populates="teacher")


class Administrator(Base, TimestampMixin):
    __tablename__ = "administrators"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    title: Mapped[str | None] = mapped_column(String(120))
    user: Mapped[User | None] = relationship(back_populates="administrator")


student_parents = Table(
    "student_parents",
    Base.metadata,
    Column("student_id", UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), primary_key=True),
    Column("parent_id", UUID(as_uuid=True), ForeignKey("parents.id", ondelete="CASCADE"), primary_key=True),
    Column("relationship", String(40)),
)


class Enrollment(Base, TimestampMixin):
    __tablename__ = "enrollments"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"))
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id"))
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    status: Mapped[str] = mapped_column(String(40), server_default="active", nullable=False)

    student: Mapped[Student] = relationship(back_populates="enrollments")
    class_: Mapped[Class] = relationship()


class_subjects = Table(
    "class_subjects",
    Base.metadata,
    Column("class_id", UUID(as_uuid=True), ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True),
    Column("subject_id", UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True),
)


class TeacherSubject(Base, TimestampMixin):
    __tablename__ = "teacher_subjects"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id"))

    teacher: Mapped[Teacher] = relationship(back_populates="assignments")
    subject: Mapped[Subject] = relationship()
    class_: Mapped[Class] = relationship()


class Timetable(Base, TimestampMixin):
    __tablename__ = "timetables"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id"))
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))


class TimetableEntry(Base, TimestampMixin):
    __tablename__ = "timetable_entries"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timetable_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("timetables.id", ondelete="CASCADE"))
    day: Mapped[str] = mapped_column(String(20))
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    room: Mapped[str | None] = mapped_column(String(40))

    subject: Mapped[Subject] = relationship()
    teacher: Mapped[Teacher] = relationship()
    timetable: Mapped[Timetable] = relationship()


class GradeType(Base, TimestampMixin):
    __tablename__ = "grade_types"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class Grade(Base, TimestampMixin):
    __tablename__ = "grades"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    grade_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("grade_types.id"))
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="20")
    term: Mapped[str] = mapped_column(String(40))

    subject: Mapped[Subject] = relationship()


class GradeHistory(Base, TimestampMixin):
    __tablename__ = "grade_history"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    grade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("grades.id"))
    old_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    new_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    changed_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(Text)


class Attendance(Base, TimestampMixin):
    __tablename__ = "attendance"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id"))
    date: Mapped[date] = mapped_column(Date)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class AttendanceRecord(Base, TimestampMixin):
    __tablename__ = "attendance_records"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attendance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attendance.id", ondelete="CASCADE"))
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"))
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(255))


class Assignment(Base, TimestampMixin):
    __tablename__ = "assignments"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(Text)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    subject: Mapped[Subject] = relationship()
    class_: Mapped[Class] = relationship()


class ResourceCategory(Base, TimestampMixin):
    __tablename__ = "resource_categories"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120))


class EducationalResource(Base, TimestampMixin):
    __tablename__ = "educational_resources"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(40))
    url: Mapped[str | None] = mapped_column(String(500))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subjects.id"))
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("resource_categories.id"))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Teacher-owned material metadata (homework/assignments/exams/tests).
    academic_level: Mapped[str | None] = mapped_column(String(120))
    term: Mapped[str | None] = mapped_column(String(40))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Secure-upload storage metadata (server-generated UUID names only).
    filename: Mapped[str | None] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    # Academic targeting (migration 0005): the class/group this material is
    # for. NULL + is_public=False keeps legacy rows teacher-only; visibility
    # is resolved server-side from enrollments, never from level strings.
    target_class_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classes.id"))
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    subject: Mapped[Subject | None] = relationship()
    target_class: Mapped["Class | None"] = relationship()


class Document(Base, TimestampMixin):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80))
    file_url: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)


class MediaFile(Base, TimestampMixin):
    __tablename__ = "media_files"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    url: Mapped[str] = mapped_column(String(500))
    filename: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(80))
    caption_en: Mapped[str | None] = mapped_column(String(255))
    caption_ar: Mapped[str | None] = mapped_column(String(255))
    alt_en: Mapped[str] = mapped_column(String(255))
    alt_ar: Mapped[str] = mapped_column(String(255))
    is_hero: Mapped[bool] = mapped_column(Boolean, default=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False)


class News(Base, TimestampMixin):
    __tablename__ = "news"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(180), unique=True)
    title_en: Mapped[str] = mapped_column(String(180))
    title_ar: Mapped[str] = mapped_column(String(180))
    body_en: Mapped[str] = mapped_column(Text)
    body_ar: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(40), default="published")
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    featured_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Announcement(Base, TimestampMixin):
    __tablename__ = "announcements"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title_en: Mapped[str] = mapped_column(String(180))
    title_ar: Mapped[str] = mapped_column(String(180))
    body_en: Mapped[str] = mapped_column(Text)
    body_ar: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="published")
    target_role: Mapped[str | None] = mapped_column(String(40))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base, TimestampMixin):
    __tablename__ = "events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title_en: Mapped[str] = mapped_column(String(180))
    title_ar: Mapped[str] = mapped_column(String(180))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    event_date: Mapped[date] = mapped_column(Date)
    event_time: Mapped[time | None] = mapped_column(Time)
    location: Mapped[str | None] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(40))
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id"))


class ActivityCategory(Base, TimestampMixin):
    __tablename__ = "activity_categories"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120))


class Activity(Base, TimestampMixin):
    __tablename__ = "activities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title_en: Mapped[str] = mapped_column(String(180))
    title_ar: Mapped[str] = mapped_column(String(180))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("activity_categories.id"))
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id"))

    category: Mapped[ActivityCategory | None] = relationship()


class GalleryAlbum(Base, TimestampMixin):
    __tablename__ = "gallery_albums"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title_en: Mapped[str] = mapped_column(String(180))
    title_ar: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80))


class GalleryImage(Base, TimestampMixin):
    __tablename__ = "gallery_images"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    album_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gallery_albums.id", ondelete="CASCADE"))
    media_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_files.id", ondelete="CASCADE"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0")


class Video(Base, TimestampMixin):
    __tablename__ = "videos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(180))
    url: Mapped[str] = mapped_column(String(500))


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    target_role: Mapped[str | None] = mapped_column(String(40))
    target_class_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classes.id"))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(180))
    body: Mapped[str | None] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContactMessage(Base, TimestampMixin):
    __tablename__ = "contact_messages"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(180))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(180))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="new")


class RegistrationRequest(Base, TimestampMixin):
    __tablename__ = "registration_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_full_name: Mapped[str] = mapped_column(String(180))
    date_of_birth: Mapped[date] = mapped_column(Date)
    parent_full_name: Mapped[str] = mapped_column(String(180))
    desired_level: Mapped[str] = mapped_column(String(120))
    previous_school: Mapped[str | None] = mapped_column(String(180))
    phone: Mapped[str] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), server_default="pending")


class TeacherForm(Base, TimestampMixin):
    """Registration form created by a teacher for competitions, activities,
    trips or events. Owned by exactly one teacher; every management
    operation is ownership-scoped server-side."""

    __tablename__ = "teacher_forms"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(Text)
    form_type: Mapped[str] = mapped_column(String(20))  # competition|activity|trip|event
    event_date: Mapped[date] = mapped_column(Date)
    event_time: Mapped[time | None] = mapped_column(Time)
    location: Mapped[str | None] = mapped_column(String(180))
    registration_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_participants: Mapped[int | None] = mapped_column(Integer)
    instructions: Mapped[str | None] = mapped_column(Text)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subjects.id"))
    # Continuous-assessment metadata. When assessment_type is NULL the row is
    # a regular registration form; when set (exam/test/quiz/oral/homework) the
    # row is a scheduled assessment and is excluded from public listings.
    assessment_type: Mapped[str | None] = mapped_column(String(20))
    academic_level: Mapped[str | None] = mapped_column(String(120))
    term: Mapped[str | None] = mapped_column(String(40))
    # Academic targeting: the class/group this content is scheduled for.
    # NULL target_class_id + is_public=False keeps legacy rows teacher-only;
    # visibility is always resolved server-side from enrollments.
    target_class_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classes.id"))
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    teacher: Mapped[Teacher] = relationship(back_populates="forms")
    subject: Mapped[Subject | None] = relationship()
    target_class: Mapped[Class | None] = relationship()
    submissions: Mapped[list["FormSubmission"]] = relationship(back_populates="form")


class FormSubmission(Base, TimestampMixin):
    """A student/public submission against a teacher form. Carries only the
    registration data; the owning teacher and admins may read it."""

    __tablename__ = "form_submissions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    form_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher_forms.id", ondelete="CASCADE"))
    student_first_name: Mapped[str] = mapped_column(String(90))
    student_last_name: Mapped[str] = mapped_column(String(90))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    age: Mapped[int | None] = mapped_column(Integer)
    parent_full_name: Mapped[str] = mapped_column(String(180))
    parent_contact: Mapped[str] = mapped_column(String(255))
    academic_level: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), server_default="submitted")  # submitted|accepted|rejected
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    form: Mapped[TeacherForm] = relationship(back_populates="submissions")
    submitted_by: Mapped[User | None] = relationship()


class Certificate(Base, TimestampMixin):
    __tablename__ = "certificates"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"))
    title: Mapped[str] = mapped_column(String(180))
    file_url: Mapped[str] = mapped_column(String(500))


class CertificateRequest(Base, TimestampMixin):
    """A school-certificate request submitted by an ordinary USER or STUDENT
    and reviewed by the manager/admin.

    Requests are persisted with a status and timestamps so the review queue is
    durable and status changes are auditable. The student identity/reference is
    captured to verify the request; for STUDENT accounts it links to the Student
    profile, otherwise it is recorded as free text.
    """

    __tablename__ = "certificate_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    requester_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id"))
    full_name: Mapped[str] = mapped_column(String(180))
    phone: Mapped[str] = mapped_column(String(40))
    place_of_birth: Mapped[str] = mapped_column(String(180))
    date_of_birth: Mapped[date] = mapped_column(Date)
    # Student identity/reference used to verify the request safely.
    student_reference: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), server_default="pending")
    reason: Mapped[str | None] = mapped_column(String(255))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SiteSettings(Base):
    __tablename__ = "site_settings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_name: Mapped[str] = mapped_column(String(180))
    tagline: Mapped[str] = mapped_column(String(255))
    logo_url: Mapped[str | None] = mapped_column(String(500))
    favicon_url: Mapped[str | None] = mapped_column(String(500))
    hero_image_url: Mapped[str | None] = mapped_column(String(500))
    instagram_url: Mapped[str | None] = mapped_column(String(500))
    instagram_username: Mapped[str | None] = mapped_column(String(80))
    github_url: Mapped[str | None] = mapped_column(String(500))
    github_username: Mapped[str | None] = mapped_column(String(80))
    facebook_url: Mapped[str | None] = mapped_column(String(500))
    youtube_url: Mapped[str | None] = mapped_column(String(500))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(Text)
    opening_hours: Mapped[str | None] = mapped_column(String(255))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(120))
    resource: Mapped[str] = mapped_column(String(120))
    resource_id: Mapped[str | None] = mapped_column(String(120))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InvitationCode(Base, TimestampMixin):
    """Single-use, expiring onboarding codes issued by the MAIN ADMIN.

    The code value is cryptographically random (secrets.token_urlsafe) —
    never sequential or predictable. Validation is server-side only:
    correct hash, not expired, not revoked, not consumed, role must match
    the invitation's authorized role.
    """

    __tablename__ = "invitation_codes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code_hash: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_prefix: Mapped[str] = mapped_column(String(16))
    authorized_role: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), server_default="active")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(255))


class OtpChallenge(Base, TimestampMixin):
    """Email one-time-password challenge.

    Security properties:
      * Only a keyed HMAC-SHA256 digest of the code is stored — never the
        plaintext. The HMAC key is the platform SECRET_KEY, so a database
        leak alone does not reveal usable codes.
      * Every challenge is bound to a single purpose (registration, staff
        onboarding, student onboarding, password reset, email change); a
        code issued for one purpose can never authorize another.
      * expires_at enforces the TTL; attempts caps failed verifications;
        consumed_at/revoked_at make successful or replaced codes single-use.
      * Rows live in PostgreSQL (not in-memory) so limits hold across
        multiple workers/instances.
    """

    __tablename__ = "otp_challenges"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purpose: Mapped[str] = mapped_column(String(40), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(64))


# Slugs used across API/UI for the exhibition/activity categories.
ACTIVITY_CATEGORY_SLUGS = {
    "sports": ["sport", "sports"],
    "cultural": ["cultural"],
    "competitions": ["competition", "competitions"],
    "trips": ["trip", "trips"],
    "graduation": ["graduation"],
}
