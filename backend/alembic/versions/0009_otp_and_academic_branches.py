"""OTP challenges + configurable academic branches

Additive-only migration:
  * otp_challenges           — persisted email OTP challenges (hashed codes,
                              purpose-bound, TTL/attempt/consumed tracking).
  * academic_branches       — administrator-managed branches (streams) per
                              education level, with optional parent streams.
  * education_levels.requires_branch — levels that mandate a branch choice.
  * classes.branch_id       — the branch a class belongs to (when the level
                              requires branches).
  * users.email_verified    — email ownership proven via OTP (legacy rows
                              keep True; only verified accounts may act as
                              students/staff).

No existing row is modified or deleted; all new columns are nullable or
carry a safe default.

Revision ID: 0009_otp_and_academic_branches
Revises: 0008_education_level_codes
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_otp_and_academic_branches"
down_revision = "0008_education_level_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "otp_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("purpose", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_otp_challenges_purpose", "otp_challenges", ["purpose"])
    op.create_index("ix_otp_challenges_email", "otp_challenges", ["email"])

    op.create_table(
        "academic_branches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("name_ar", sa.String(length=120), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("level_id", sa.Uuid(), sa.ForeignKey("education_levels.id"), nullable=False),
        sa.Column("parent_branch_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["parent_branch_id"], ["academic_branches.id"]),
    )
    op.create_unique_constraint("uq_academic_branches_code", "academic_branches", ["code"])

    op.add_column("education_levels", sa.Column("requires_branch", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(
        "classes",
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("academic_branches.id"), nullable=True),
    )
    op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("users", "email_verified")
    op.drop_column("classes", "branch_id")
    op.drop_column("education_levels", "requires_branch")
    op.drop_constraint("uq_academic_branches_code", "academic_branches", type_="unique")
    op.drop_table("academic_branches")
    op.drop_index("ix_otp_challenges_email", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_purpose", table_name="otp_challenges")
    op.drop_table("otp_challenges")
