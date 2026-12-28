import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG_A = "a" * 48
STRONG_B = "b" * 48


def make_settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+psycopg://user:pass@localhost:5432/db",
        "secret_key": STRONG_A,
        "refresh_secret_key": STRONG_B,
        "environment": "production",
        "supabase_url": "https://example.supabase.co",
        "supabase_service_role_key": "test-service-role-key",
        "supabase_storage_bucket": "educational-documents",
    }
    values.update(overrides)
    return Settings(**values)


def test_development_allows_example_secrets():
    settings = make_settings(
        environment="development",
        secret_key="change-this-access-secret",
        refresh_secret_key="change-this-refresh-secret",
    )
    assert settings.secret_key == "change-this-access-secret"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("secret_key", "change-this-access-secret"),
        ("refresh_secret_key", "change-this-refresh-secret"),
        ("secret_key", "too-short"),
        ("refresh_secret_key", ""),
    ],
)
def test_production_rejects_weak_secrets(field, value):
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


def test_production_rejects_shared_signing_keys():
    with pytest.raises(ValidationError):
        make_settings(secret_key=STRONG_A, refresh_secret_key=STRONG_A)


def test_production_accepts_strong_distinct_secrets():
    settings = make_settings()
    assert settings.is_production
    assert settings.secret_key != settings.refresh_secret_key
    assert settings.supabase_storage_configured


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("supabase_url", ""),
        ("supabase_service_role_key", ""),
        ("supabase_storage_bucket", ""),
    ],
)
def test_production_requires_supabase_storage(field, value):
    with pytest.raises(ValidationError, match="local document storage is not durable"):
        make_settings(**{field: value})


def test_development_allows_local_document_fallback():
    settings = make_settings(
        environment="development",
        supabase_url="",
        supabase_service_role_key="",
        supabase_storage_bucket="",
    )
    assert not settings.supabase_storage_configured
