from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.db.base import Base
from app import models

config = context.config

# Migrations run over a direct connection when the provider offers one
# (ALEMBIC_DATABASE_URL). Transaction poolers (for example Supabase port 6543)
# do not support every session-level feature Alembic may use. Locally this
# falls back to DATABASE_URL, so existing setups are unchanged.
migration_url = settings.alembic_database_url or settings.database_url

# ConfigParser applies %-interpolation when reading ini values back, so a
# URL-encoded password (%23, %2C, %2B, ...) would raise "invalid interpolation
# syntax". Escaping % as %% is unescaped by the parser on read — the URL
# reaches SQLAlchemy byte-for-byte identical.
config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=migration_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
