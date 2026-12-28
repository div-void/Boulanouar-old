"""TOTP two-factor authentication: user columns + one-time backup codes

Revision ID: 0007_totp_2fa
Revises: 0006_academic_integrity
Create Date: 2026-09-30
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_totp_2fa"
down_revision = "0006_academic_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # TOTP columns on users. Secrets are stored as AEAD ciphertext strings,
    # never plaintext; pending-setup secret is separable and time-boxed.
    op.add_column("users", sa.Column("totp_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("totp_secret_ciphertext", sa.String(length=1024), nullable=True))
    op.add_column("users", sa.Column("totp_pending_secret_ciphertext", sa.String(length=1024), nullable=True))
    op.add_column("users", sa.Column("totp_pending_secret_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("totp_enabled_at", sa.DateTime(timezone=True), nullable=True))

    # One-time recovery codes (hashes only).
    op.create_table(
        "user_backup_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_user_backup_codes_user_id", "user_backup_codes", ["user_id"])
    op.create_index("ix_user_backup_codes_code_hash", "user_backup_codes", ["code_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_user_backup_codes_code_hash", table_name="user_backup_codes")
    op.drop_index("ix_user_backup_codes_user_id", table_name="user_backup_codes")
    op.drop_table("user_backup_codes")
    op.drop_column("users", "totp_enabled_at")
    op.drop_column("users", "totp_pending_secret_at")
    op.drop_column("users", "totp_pending_secret_ciphertext")
    op.drop_column("users", "totp_secret_ciphertext")
    op.drop_column("users", "totp_enabled")
