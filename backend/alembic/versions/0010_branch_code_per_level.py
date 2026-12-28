"""branch codes are unique per education level (not globally)

Academic branches are created per education level, so the same institutional
code (e.g. "SCI" for the Sciences stream) may legitimately exist in more than
one level. Uniqueness now applies to (level_id, code) — the branch identity
remains the UUID; codes are human-friendly stable labels within a level.

Revision ID: 0010_branch_code_per_level
Revises: 0009_otp_and_academic_branches
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_branch_code_per_level"
down_revision = "0009_otp_and_academic_branches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_academic_branches_code", "academic_branches", type_="unique")
    op.create_unique_constraint("uq_academic_branches_level_code", "academic_branches", ["level_id", "code"])


def downgrade() -> None:
    op.drop_constraint("uq_academic_branches_level_code", "academic_branches", type_="unique")
    op.create_unique_constraint("uq_academic_branches_code", "academic_branches", ["code"])
