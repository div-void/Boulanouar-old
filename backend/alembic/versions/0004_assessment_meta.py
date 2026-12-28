"""assessment metadata on teacher forms + registration subject link

Revision ID: 0004_assessment_meta
Revises: 0003_teacher_forms
Create Date: 2026-09-09
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_assessment_meta"
down_revision = "0003_teacher_forms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Continuous-assessment metadata. assessment_type IS NULL for regular
    # registration forms; non-null marks a scheduled assessment
    # (exam/test/quiz/oral/homework) that is excluded from public listings.
    op.add_column("teacher_forms", sa.Column("assessment_type", sa.String(20), nullable=True))
    op.add_column("teacher_forms", sa.Column("academic_level", sa.String(120), nullable=True))
    op.add_column("teacher_forms", sa.Column("term", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("teacher_forms", "term")
    op.drop_column("teacher_forms", "academic_level")
    op.drop_column("teacher_forms", "assessment_type")
