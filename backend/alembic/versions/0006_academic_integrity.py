"""academic integrity: enrollment/targeting indexes + unique teaching assignments

Revision ID: 0006_academic_integrity
Revises: 0005_academic_targeting
Create Date: 2026-09-10

Hot-path indexes for the academic visibility model:
- enrollments(student_id): every content-visibility decision filters by
  active student enrollments.
- enrollments(class_id): class fan-out (notification delivery, class lists).
- teacher_forms/educational_resources(target_class_id): targeted-content
  filters.

Uniqueness: (teacher, subject, class) on teacher_subjects — prevents
duplicate teaching assignments; the app-level 409 check remains for a
friendly message, the constraint is the true guard.
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_academic_integrity"
down_revision = "0005_academic_targeting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Visibility hot paths.
    op.create_index("ix_enrollments_student", "enrollments", ["student_id"])
    op.create_index("ix_enrollments_class", "enrollments", ["class_id"])
    op.create_index("ix_teacher_forms_target_class", "teacher_forms", ["target_class_id"])
    op.create_index("ix_resources_target_class", "educational_resources", ["target_class_id"])

    # One teaching assignment per (teacher, subject, class) — dedupe any
    # pre-existing duplicates before enforcing, keeping the earliest row.
    op.execute(
        """
        DELETE FROM teacher_subjects a
        USING teacher_subjects b
        WHERE a.id > b.id
          AND a.teacher_id = b.teacher_id
          AND a.subject_id = b.subject_id
          AND a.class_id = b.class_id
        """
    )
    op.create_unique_constraint(
        "uq_teacher_subjects_scope", "teacher_subjects", ["teacher_id", "subject_id", "class_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_teacher_subjects_scope", "teacher_subjects", type_="unique")
    op.drop_index("ix_resources_target_class", table_name="educational_resources")
    op.drop_index("ix_teacher_forms_target_class", table_name="teacher_forms")
    op.drop_index("ix_enrollments_class", table_name="enrollments")
    op.drop_index("ix_enrollments_student", table_name="enrollments")
