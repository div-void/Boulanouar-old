"""teacher specialization, teacher forms, submissions and material metadata

Revision ID: 0003_teacher_forms
Revises: 0002_invitation_codes
Create Date: 2026-09-09
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_teacher_forms"
down_revision = "0002_invitation_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Teacher specialization — canonical subject taxonomy (seeded separately).
    op.add_column("teachers", sa.Column("specialization_subject_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_teachers_specialization_subject", "teachers", "subjects", ["specialization_subject_id"], ["id"])

    # Teacher-owned registration forms (competitions/activities/trips/events).
    op.create_table(
        "teacher_forms",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id"), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("form_type", sa.String(20), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_time", sa.Time()),
        sa.Column("location", sa.String(180)),
        sa.Column("registration_deadline", sa.DateTime(timezone=True)),
        sa.Column("max_participants", sa.Integer()),
        sa.Column("instructions", sa.Text()),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_open", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_teacher_forms_teacher", "teacher_forms", ["teacher_id"])
    op.create_index("ix_teacher_forms_type_published", "teacher_forms", ["form_type", "is_published"])

    # Submissions against teacher forms.
    op.create_table(
        "form_submissions",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("form_id", sa.Uuid(), sa.ForeignKey("teacher_forms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_first_name", sa.String(90), nullable=False),
        sa.Column("student_last_name", sa.String(90), nullable=False),
        sa.Column("date_of_birth", sa.Date()),
        sa.Column("age", sa.Integer()),
        sa.Column("parent_full_name", sa.String(180), nullable=False),
        sa.Column("parent_contact", sa.String(255), nullable=False),
        sa.Column("academic_level", sa.String(120), nullable=False),
        sa.Column("status", sa.String(20), server_default="submitted", nullable=False),
        sa.Column("submitted_by_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_form_submissions_form", "form_submissions", ["form_id"])

    # Educational material metadata on the existing resource model.
    op.add_column("educational_resources", sa.Column("academic_level", sa.String(120), nullable=True))
    op.add_column("educational_resources", sa.Column("term", sa.String(40), nullable=True))
    op.add_column("educational_resources", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("educational_resources", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("educational_resources", sa.Column("filename", sa.String(255), nullable=True))
    op.add_column("educational_resources", sa.Column("mime_type", sa.String(120), nullable=True))
    op.add_column("educational_resources", sa.Column("size_bytes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("educational_resources", "size_bytes")
    op.drop_column("educational_resources", "mime_type")
    op.drop_column("educational_resources", "filename")
    op.drop_column("educational_resources", "published_at")
    op.drop_column("educational_resources", "due_at")
    op.drop_column("educational_resources", "term")
    op.drop_column("educational_resources", "academic_level")
    op.drop_index("ix_form_submissions_form", table_name="form_submissions")
    op.drop_table("form_submissions")
    op.drop_index("ix_teacher_forms_type_published", table_name="teacher_forms")
    op.drop_index("ix_teacher_forms_teacher", table_name="teacher_forms")
    op.drop_table("teacher_forms")
    op.drop_constraint("fk_teachers_specialization_subject", "teachers", type_="foreignkey")
    op.drop_column("teachers", "specialization_subject_id")
