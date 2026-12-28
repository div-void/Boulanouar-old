"""invitation codes

Revision ID: 0002_invitation_codes
Revises: 0001_initial
Create Date: 2026-09-07
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_invitation_codes"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invitation_codes",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code_hash", sa.String(255), nullable=False),
        sa.Column("display_prefix", sa.String(16), nullable=False),
        sa.Column("authorized_role", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("used_by_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("note", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_invitation_codes_code_hash", "invitation_codes", ["code_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_invitation_codes_code_hash", table_name="invitation_codes")
    op.drop_table("invitation_codes")
