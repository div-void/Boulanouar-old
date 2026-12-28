"""academic targeting: class/level links on teacher content + notification class filter

Revision ID: 0005_academic_targeting
Revises: 0004_assessment_meta
Create Date: 2026-09-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_academic_targeting"
down_revision = "0004_assessment_meta"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Teacher content (assessments + materials) gains a real class/group FK
    # so visibility is decided by enrollment, not by free-text level strings.
    op.add_column("teacher_forms", sa.Column("target_class_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_teacher_forms_target_class", "teacher_forms", "classes", ["target_class_id"], ["id"]
    )
    op.add_column("educational_resources", sa.Column("target_class_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_resources_target_class", "educational_resources", "classes", ["target_class_id"], ["id"]
    )
    op.add_column("teacher_forms", sa.Column("is_public", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("educational_resources", sa.Column("is_public", sa.Boolean(), server_default=sa.false(), nullable=False))
    # Notifications: index for the per-class visibility filter.
    op.create_index("ix_notifications_target_class", "notifications", ["target_class_id"])


def downgrade() -> None:
    op.drop_index("ix_notifications_target_class", table_name="notifications")
    op.drop_column("educational_resources", "is_public")
    op.drop_column("teacher_forms", "is_public")
    op.drop_constraint("fk_resources_target_class", "educational_resources", type_="foreignkey")
    op.drop_column("educational_resources", "target_class_id")
    op.drop_constraint("fk_teacher_forms_target_class", "teacher_forms", type_="foreignkey")
    op.drop_column("teacher_forms", "target_class_id")
