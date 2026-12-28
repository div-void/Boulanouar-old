"""certificate request workflow

Adds the `certificate_requests` table backing the school certificate request
and review workflow. Purely additive; no existing table or row is modified.

Revision ID: 0011_certificate_requests
Revises: 0010_branch_code_per_level
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_certificate_requests"
down_revision = "0010_branch_code_per_level"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "certificate_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requester_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=True),
        sa.Column("full_name", sa.String(length=180), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=False),
        sa.Column("place_of_birth", sa.String(length=180), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("student_reference", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("certificate_requests")
