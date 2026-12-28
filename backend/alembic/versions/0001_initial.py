"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-21
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def uuid_pk():
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def timestamps():
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.create_table("roles", uuid_pk(), sa.Column("name", sa.String(40), unique=True, nullable=False), *timestamps())
    op.create_table("permissions", uuid_pk(), sa.Column("code", sa.String(80), unique=True, nullable=False), sa.Column("description", sa.String(255)), *timestamps())
    op.create_table("role_permissions", sa.Column("role_id", sa.Uuid(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True), sa.Column("permission_id", sa.Uuid(), sa.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True))
    op.create_table("users", uuid_pk(), sa.Column("email", sa.String(255), unique=True, nullable=False, index=True), sa.Column("password_hash", sa.String(255), nullable=False), sa.Column("full_name", sa.String(180), nullable=False), sa.Column("role_id", sa.Uuid(), sa.ForeignKey("roles.id"), nullable=False), sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False), sa.Column("last_login_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_table("academic_years", uuid_pk(), sa.Column("name", sa.String(40), unique=True, nullable=False), sa.Column("starts_on", sa.Date()), sa.Column("ends_on", sa.Date()), sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False), *timestamps())
    op.create_table("education_levels", uuid_pk(), sa.Column("name_en", sa.String(120), nullable=False), sa.Column("name_ar", sa.String(120), nullable=False), sa.Column("stage", sa.String(40), nullable=False), *timestamps())
    op.create_table("classes", uuid_pk(), sa.Column("name", sa.String(80), nullable=False), sa.Column("level_id", sa.Uuid(), sa.ForeignKey("education_levels.id"), nullable=False), sa.Column("academic_year_id", sa.Uuid(), sa.ForeignKey("academic_years.id"), nullable=False), sa.Column("room", sa.String(40)), *timestamps())
    op.create_table("subjects", uuid_pk(), sa.Column("name_en", sa.String(120), nullable=False), sa.Column("name_ar", sa.String(120), nullable=False), sa.Column("code", sa.String(40), unique=True), *timestamps())
    op.create_table("students", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True), sa.Column("student_number", sa.String(40), unique=True, nullable=False), sa.Column("date_of_birth", sa.Date()), *timestamps())
    op.create_table("parents", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True), sa.Column("phone", sa.String(40)), *timestamps())
    op.create_table("teachers", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True), sa.Column("employee_number", sa.String(40), unique=True), *timestamps())
    op.create_table("administrators", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True), sa.Column("title", sa.String(120)), *timestamps())
    op.create_table("student_parents", sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id", ondelete="CASCADE"), primary_key=True), sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("parents.id", ondelete="CASCADE"), primary_key=True), sa.Column("relationship", sa.String(40)))
    op.create_table("enrollments", uuid_pk(), sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False), sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False), sa.Column("academic_year_id", sa.Uuid(), sa.ForeignKey("academic_years.id"), nullable=False), sa.Column("status", sa.String(40), server_default="active", nullable=False), *timestamps())
    op.create_table("class_subjects", sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True))
    op.create_table("teacher_subjects", uuid_pk(), sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id"), nullable=False), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False), sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False), *timestamps())
    op.create_table("timetables", uuid_pk(), sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False), sa.Column("academic_year_id", sa.Uuid(), sa.ForeignKey("academic_years.id"), nullable=False), *timestamps())
    op.create_table("timetable_entries", uuid_pk(), sa.Column("timetable_id", sa.Uuid(), sa.ForeignKey("timetables.id", ondelete="CASCADE"), nullable=False), sa.Column("day", sa.String(20), nullable=False), sa.Column("start_time", sa.Time(), nullable=False), sa.Column("end_time", sa.Time(), nullable=False), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False), sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id"), nullable=False), sa.Column("room", sa.String(40)), *timestamps())
    op.create_table("grade_types", uuid_pk(), sa.Column("name", sa.String(80), nullable=False), sa.Column("weight", sa.Numeric(5, 2), nullable=False), *timestamps())
    op.create_table("grades", uuid_pk(), sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False), sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id"), nullable=False), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False), sa.Column("grade_type_id", sa.Uuid(), sa.ForeignKey("grade_types.id"), nullable=False), sa.Column("score", sa.Numeric(5, 2), nullable=False), sa.Column("max_score", sa.Numeric(5, 2), server_default="20", nullable=False), sa.Column("term", sa.String(40), nullable=False), *timestamps())
    op.create_table("grade_history", uuid_pk(), sa.Column("grade_id", sa.Uuid(), sa.ForeignKey("grades.id"), nullable=False), sa.Column("old_score", sa.Numeric(5, 2)), sa.Column("new_score", sa.Numeric(5, 2), nullable=False), sa.Column("changed_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False), sa.Column("reason", sa.Text()), *timestamps())
    op.create_table("attendance", uuid_pk(), sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False), sa.Column("date", sa.Date(), nullable=False), sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False), *timestamps())
    op.create_table("attendance_records", uuid_pk(), sa.Column("attendance_id", sa.Uuid(), sa.ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False), sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False), sa.Column("status", sa.String(20), nullable=False), sa.Column("note", sa.String(255)), *timestamps())
    op.create_table("assignments", uuid_pk(), sa.Column("title", sa.String(180), nullable=False), sa.Column("description", sa.Text()), sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False), sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id"), nullable=False), sa.Column("due_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_table("resource_categories", uuid_pk(), sa.Column("name_en", sa.String(120), nullable=False), sa.Column("name_ar", sa.String(120), nullable=False), *timestamps())
    op.create_table("educational_resources", uuid_pk(), sa.Column("title", sa.String(180), nullable=False), sa.Column("description", sa.Text()), sa.Column("type", sa.String(40), nullable=False), sa.Column("url", sa.String(500)), sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id")), sa.Column("category_id", sa.Uuid(), sa.ForeignKey("resource_categories.id")), sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False), *timestamps())
    op.create_table("documents", uuid_pk(), sa.Column("title", sa.String(180), nullable=False), sa.Column("category", sa.String(80), nullable=False), sa.Column("file_url", sa.String(500), nullable=False), sa.Column("mime_type", sa.String(120), nullable=False), sa.Column("size_bytes", sa.Integer(), nullable=False), *timestamps())
    op.create_table("media_files", uuid_pk(), sa.Column("url", sa.String(500), nullable=False), sa.Column("filename", sa.String(255), nullable=False), sa.Column("category", sa.String(80), nullable=False), sa.Column("caption_en", sa.String(255)), sa.Column("caption_ar", sa.String(255)), sa.Column("alt_en", sa.String(255), nullable=False), sa.Column("alt_ar", sa.String(255), nullable=False), sa.Column("is_hero", sa.Boolean(), server_default=sa.false(), nullable=False), sa.Column("is_featured", sa.Boolean(), server_default=sa.false(), nullable=False), *timestamps())
    op.create_table("news", uuid_pk(), sa.Column("slug", sa.String(180), unique=True, nullable=False), sa.Column("title_en", sa.String(180), nullable=False), sa.Column("title_ar", sa.String(180), nullable=False), sa.Column("body_en", sa.Text(), nullable=False), sa.Column("body_ar", sa.Text(), nullable=False), sa.Column("category", sa.String(80), nullable=False), sa.Column("status", sa.String(40), nullable=False), sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False), sa.Column("featured_image_id", sa.Uuid(), sa.ForeignKey("media_files.id")), sa.Column("published_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_table("announcements", uuid_pk(), sa.Column("title_en", sa.String(180), nullable=False), sa.Column("title_ar", sa.String(180), nullable=False), sa.Column("body_en", sa.Text(), nullable=False), sa.Column("body_ar", sa.Text(), nullable=False), sa.Column("status", sa.String(40), nullable=False), sa.Column("target_role", sa.String(40)), sa.Column("published_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_table("events", uuid_pk(), sa.Column("title_en", sa.String(180), nullable=False), sa.Column("title_ar", sa.String(180), nullable=False), sa.Column("description_en", sa.Text()), sa.Column("description_ar", sa.Text()), sa.Column("event_date", sa.Date(), nullable=False), sa.Column("event_time", sa.Time()), sa.Column("location", sa.String(180)), sa.Column("category", sa.String(80), nullable=False), sa.Column("status", sa.String(40), nullable=False), sa.Column("image_id", sa.Uuid(), sa.ForeignKey("media_files.id")), *timestamps())
    op.create_table("activity_categories", uuid_pk(), sa.Column("name_en", sa.String(120), nullable=False), sa.Column("name_ar", sa.String(120), nullable=False), *timestamps())
    op.create_table("activities", uuid_pk(), sa.Column("title_en", sa.String(180), nullable=False), sa.Column("title_ar", sa.String(180), nullable=False), sa.Column("description_en", sa.Text()), sa.Column("description_ar", sa.Text()), sa.Column("category_id", sa.Uuid(), sa.ForeignKey("activity_categories.id")), sa.Column("image_id", sa.Uuid(), sa.ForeignKey("media_files.id")), *timestamps())
    op.create_table("gallery_albums", uuid_pk(), sa.Column("title_en", sa.String(180), nullable=False), sa.Column("title_ar", sa.String(180), nullable=False), sa.Column("category", sa.String(80), nullable=False), *timestamps())
    op.create_table("gallery_images", uuid_pk(), sa.Column("album_id", sa.Uuid(), sa.ForeignKey("gallery_albums.id", ondelete="CASCADE"), nullable=False), sa.Column("media_id", sa.Uuid(), sa.ForeignKey("media_files.id", ondelete="CASCADE"), nullable=False), sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False), *timestamps())
    op.create_table("videos", uuid_pk(), sa.Column("title", sa.String(180), nullable=False), sa.Column("url", sa.String(500), nullable=False), *timestamps())
    op.create_table("notifications", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id")), sa.Column("target_role", sa.String(40)), sa.Column("target_class_id", sa.Uuid(), sa.ForeignKey("classes.id")), sa.Column("type", sa.String(40), nullable=False), sa.Column("title", sa.String(180), nullable=False), sa.Column("body", sa.Text()), sa.Column("read_at", sa.DateTime(timezone=True)), *timestamps())
    op.create_table("contact_messages", uuid_pk(), sa.Column("name", sa.String(180), nullable=False), sa.Column("email", sa.String(255), nullable=False), sa.Column("phone", sa.String(40)), sa.Column("subject", sa.String(180), nullable=False), sa.Column("message", sa.Text(), nullable=False), sa.Column("status", sa.String(40), server_default="new", nullable=False), *timestamps())
    op.create_table("registration_requests", uuid_pk(), sa.Column("student_full_name", sa.String(180), nullable=False), sa.Column("date_of_birth", sa.Date(), nullable=False), sa.Column("parent_full_name", sa.String(180), nullable=False), sa.Column("desired_level", sa.String(120), nullable=False), sa.Column("previous_school", sa.String(180)), sa.Column("phone", sa.String(40), nullable=False), sa.Column("email", sa.String(255)), sa.Column("address", sa.Text()), sa.Column("status", sa.String(40), server_default="pending", nullable=False), *timestamps())
    op.create_table("certificates", uuid_pk(), sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False), sa.Column("title", sa.String(180), nullable=False), sa.Column("file_url", sa.String(500), nullable=False), *timestamps())
    op.create_table("site_settings", uuid_pk(), sa.Column("institution_name", sa.String(180), nullable=False), sa.Column("tagline", sa.String(255), nullable=False), sa.Column("logo_url", sa.String(500)), sa.Column("favicon_url", sa.String(500)), sa.Column("hero_image_url", sa.String(500)), sa.Column("instagram_url", sa.String(500)), sa.Column("instagram_username", sa.String(80)), sa.Column("github_url", sa.String(500)), sa.Column("github_username", sa.String(80)), sa.Column("facebook_url", sa.String(500)), sa.Column("youtube_url", sa.String(500)), sa.Column("contact_email", sa.String(255)), sa.Column("contact_phone", sa.String(80)), sa.Column("address", sa.Text()), sa.Column("opening_hours", sa.String(255)), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table("audit_logs", uuid_pk(), sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id")), sa.Column("action", sa.String(120), nullable=False), sa.Column("resource", sa.String(120), nullable=False), sa.Column("resource_id", sa.String(120)), sa.Column("ip_address", sa.String(64)), sa.Column("metadata", sa.JSON()), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_grades_student_subject", "grades", ["student_id", "subject_id"])
    op.create_index("ix_attendance_records_student", "attendance_records", ["student_id"])
    op.create_index("ix_teacher_subjects_scope", "teacher_subjects", ["teacher_id", "class_id", "subject_id"])


def downgrade() -> None:
    for table in reversed([
        "roles","permissions","role_permissions","users","academic_years","education_levels","classes","subjects","students","parents","teachers","administrators","student_parents","enrollments","class_subjects","teacher_subjects","timetables","timetable_entries","grade_types","grades","grade_history","attendance","attendance_records","assignments","resource_categories","educational_resources","documents","media_files","news","announcements","events","activity_categories","activities","gallery_albums","gallery_images","videos","notifications","contact_messages","registration_requests","certificates","site_settings","audit_logs"
    ]):
        op.drop_table(table)
