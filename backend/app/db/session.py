from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# prepare_threshold=None disables psycopg3 automatic prepared statements.
# Supabase's PgBouncer pooler (port 6543, transaction mode) routes each
# statement over pooled server connections, so session-level prepared
# statements leak across pool members and raise
# psycopg.errors.DuplicatePreparedStatement ("_pg3_0 already exists").
# The connect arg is accepted by psycopg3 and ignored by other drivers.
#
# pool_recycle: the Supabase pooler silently drops long-lived client
# connections (SSL SYSCALL error: EOF detected). pre_ping covers connections
# idle in the pool, but cannot guard a connection that dies mid-flight;
# recycling caps the exposure window.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"prepare_threshold": None},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        # Discard any uncommitted/failed transaction state before returning
        # the connection to the pool; close() alone would leave a poisoned
        # session on rollback-needing errors.
        db.rollback()
        db.close()
