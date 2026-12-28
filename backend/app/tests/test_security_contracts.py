import re
from datetime import timedelta, timezone
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from jose import JWTError

from app.core.config import settings
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.db.base import Base
from app.models import RoleName


def test_required_roles_are_exact():
    # SUPER_ADMIN = General Admin, ADMIN = Institution Director/Manager,
    # plus TEACHER, STUDENT, PARENT and USER (regular user).
    assert {role.value for role in RoleName} == {"SUPER_ADMIN", "ADMIN", "TEACHER", "STUDENT", "PARENT", "USER"}


def test_seed_contains_no_hardcoded_credentials():
    """The bootstrap seed must never embed a password in source."""
    from pathlib import Path

    seed_source = Path(__file__).resolve().parents[1] / "db" / "seed.py"
    source = seed_source.read_text(encoding="utf-8")
    assert "hash_password(" not in source or "admin_password" in source or "token_urlsafe" in source
    # No literal password argument anywhere in the seed:
    import re

    assert not re.search(r'hash_password\(\s*["\']', source), "seed must not hash a hardcoded literal password"


# ---------------------------------------------------------------------------
# Tokens: access vs refresh separation
# ---------------------------------------------------------------------------


def test_access_and_refresh_tokens_use_distinct_types_and_keys():
    access = create_token(uuid4(), "STUDENT", timedelta(minutes=5))
    refresh = create_token(uuid4(), "STUDENT", timedelta(minutes=5), refresh=True)
    assert decode_token(access)["typ"] == "access"
    assert decode_token(refresh, expected_type="refresh")["typ"] == "refresh"

    with pytest.raises(JWTError):
        # A refresh token must never validate as an access token.
        decode_token(refresh, expected_type="access")

    with pytest.raises(JWTError):
        # An access token must never validate as a refresh token.
        decode_token(access, expected_type="refresh")


def test_expired_tokens_are_rejected():
    expired = create_token(uuid4(), "TEACHER", timedelta(minutes=-1))
    with pytest.raises(JWTError):
        decode_token(expired)


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------


def test_password_hashing_roundtrip():
    hashed = hash_password("demo-password")
    assert hashed != "demo-password"
    assert verify_password("demo-password", hashed)
    assert not verify_password("wrong-password", hashed)


# ---------------------------------------------------------------------------
# RBAC dependencies (pure logic — no database required)
# ---------------------------------------------------------------------------


def _user_with_role(role_value: str) -> SimpleNamespace:
    return SimpleNamespace(role=SimpleNamespace(name=role_value))


def test_require_roles_allows_permitted_role():
    from app.api.deps import require_roles

    checker = require_roles(RoleName.ADMIN, RoleName.SUPER_ADMIN)
    manager = _user_with_role(RoleName.ADMIN.value)
    assert checker(user=manager) is manager


def test_require_roles_rejects_insufficient_role():
    from app.api.deps import require_roles

    checker = require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)
    student = _user_with_role(RoleName.STUDENT.value)
    with pytest.raises(HTTPException) as excinfo:
        checker(user=student)
    assert excinfo.value.status_code == 403


def test_role_escalation_paths_are_guarded():
    """Students/teachers/parents/user roles must never satisfy admin checks."""
    from app.api.deps import require_roles

    checker = require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)
    for role in ("TEACHER", "STUDENT", "PARENT", "USER"):
        with pytest.raises(HTTPException):
            checker(user=_user_with_role(role))


# ---------------------------------------------------------------------------
# OAuth configuration contract: providers stay disabled until env is set
# ---------------------------------------------------------------------------


def test_oauth_providers_disabled_by_default(monkeypatch):
    # Apple sign-in is retired: only Google and Facebook remain configurable.
    for provider in ("google", "facebook"):
        monkeypatch.setattr(settings, f"oauth_{provider}_client_id", "", raising=False)
        monkeypatch.setattr(settings, f"oauth_{provider}_client_secret", "", raising=False)
        assert settings.oauth_provider_configured(provider) is False


def test_apple_provider_is_retired():
    """The Apple OAuth integration is fully retired: no config fields, no
    provider constant, no authorize URL."""
    from app.api.routes import auth as auth_module

    assert not hasattr(settings, "oauth_apple_client_id")
    assert not hasattr(settings, "oauth_apple_client_secret")
    assert "apple" not in auth_module.OAUTH_PROVIDERS
    assert "apple" not in auth_module.OAUTH_AUTHORIZE_URLS
    assert "apple" not in auth_module.OAUTH_IMPLEMENTED_PROVIDERS


def test_oauth_provider_enabled_only_with_id_and_secret(monkeypatch):
    monkeypatch.setattr(settings, "oauth_google_client_id", "client-id", raising=False)
    monkeypatch.setattr(settings, "oauth_google_client_secret", "", raising=False)
    assert settings.oauth_provider_configured("google") is False
    monkeypatch.setattr(settings, "oauth_google_client_secret", "client-secret", raising=False)
    assert settings.oauth_provider_configured("google") is True


def test_unknown_provider_reports_not_configured():
    assert settings.oauth_provider_configured("myspace") is False


# ---------------------------------------------------------------------------
# Model <-> migration parity: models must mirror the applied schema exactly
# so the provided external DATABASE_URL can be migrated and used verbatim.
# ---------------------------------------------------------------------------


def test_models_match_migrations_tables():
    versions_dir = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    created: set[str] = set()
    for migration_file in sorted(versions_dir.glob("*.py")):
        source = migration_file.read_text(encoding="utf-8")
        # Only the upgrade() branch of each migration defines the final schema;
        # downgrade branches exist to revert, not to shape it.
        if "def upgrade()" not in source or "def downgrade()" not in source:
            continue
        upgrade_section = source.split("def upgrade()")[1].split("def downgrade()")[0]
        created |= set(re.findall(r'op\.create_table\(\s*"([a-z_]+)"', upgrade_section))
    model_tables = set(Base.metadata.tables)

    assert created == model_tables, (
        f"Migration/model drift. Missing models: {sorted(created - model_tables)}. "
        f"Extra models: {sorted(model_tables - created)}"
    )


def test_migration_added_columns_are_mapped_on_models():
    """Every column added by a migration (op.add_column) must exist on the
    matching ORM model — catches the class-targeting drift class of bug where
    the database schema advances but the model forgets the column."""
    versions_dir = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    added: set[tuple[str, str]] = set()
    for migration_file in sorted(versions_dir.glob("*.py")):
        source = migration_file.read_text(encoding="utf-8")
        if "def upgrade()" not in source:
            continue
        upgrade_section = source.split("def upgrade()")[1].split("def downgrade()")[0]
        for table, column in re.findall(r'op\.add_column\(\s*"([a-z_]+)",\s*sa\.Column\(\s*"([a-z_]+)"', upgrade_section):
            added.add((table, column))

    missing = [
        (table, column)
        for table, column in sorted(added)
        if table in Base.metadata.tables and column not in Base.metadata.tables[table].columns
    ]
    assert not missing, f"Migrations added columns that no model maps: {missing}"


def test_audit_log_never_stores_plaintext_password_fields():
    from app.models import User

    columns = {column.name for column in User.__table__.columns}
    assert "password_hash" in columns  # hashed storage column exists
    assert "password" not in columns  # no plaintext column
