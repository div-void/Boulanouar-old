# Database

HBI uses PostgreSQL through SQLAlchemy 2.x and Alembic. The production database
is hosted on **Supabase**.

The schema uses UUID primary keys, foreign keys, timestamps, and soft-delete
columns where administrative recovery is useful.

Important authorization relationships:

- `student_parents` restricts parent access to their own children.
- `teacher_subjects` and class assignments restrict teacher grade, attendance, and assignment changes.
- `role_permissions` defines administrative capabilities.
- `audit_logs` records sensitive administrative and academic operations.

## Why Supabase

- Managed PostgreSQL with a free tier suitable for a small school portal.
- Connection pooling (Supavisor) for the API and a direct/session endpoint for
  migrations.
- Standard PostgreSQL wire protocol: SQLAlchemy, psycopg3, Alembic and
  `pg_dump` work without a provider-specific driver.
- The database, dashboard and storage console live in one place.

Trade-offs to plan around:

- The free database is small (500 MB at the time of writing); uploaded media
  must stay on the Render disk or object storage, not in PostgreSQL.
- Free projects pause after a period of inactivity and may need to be resumed
  from the Supabase dashboard.
- Point-in-time recovery and scheduled backups are paid features. Export a
  `pg_dump` regularly and keep it outside Supabase.
- Check the current limits and pricing before launch:
  <https://supabase.com/pricing>.

## Connection configuration

### Driver and URL format

The project uses **psycopg 3** (`psycopg[binary]==3.2.2`). `psycopg2` is not
installed, so the URL must keep the `postgresql+psycopg://` scheme.

```text
postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@<pooler-host>:5432/postgres?sslmode=require
```

- `<project-ref>` is the Supabase project reference.
- `<PASSWORD>` is the database password set when the project was created.
- `<pooler-host>` is the Supabase pooler hostname shown in
  **Project Settings → Database → Connection string**.
- `sslmode=require` is required for Supabase.
- URL-encode special characters in the password (`@` → `%40`, `#` → `%23`,
  `%` → `%25`, `/` → `%2F`, `:` → `%3A`, `?` → `%3F`, `&` → `%26`).

### Pooled runtime vs migrations

Supabase exposes several connection modes:

| Purpose | Mode | Port | Environment variable |
| --- | --- | --- | --- |
| FastAPI runtime | Session pooler | `5432` | `DATABASE_URL` |
| Alembic migrations / `pg_dump` | Session pooler or direct | `5432` | `ALEMBIC_DATABASE_URL` |
| Very high connection counts | Transaction pooler | `6543` | Not recommended for this app |

Use the **session pooler** for both the API and Alembic. It keeps
session-level features available while still pooling connections. The
transaction pooler on port `6543` is not suitable for Alembic migrations.

The engine in `backend/app/db/session.py` already sets:

- `pool_pre_ping=True` to discard dead pooled connections;
- `pool_recycle=300` to cap connection lifetime;
- `prepare_threshold=None` to disable psycopg3 automatic prepared statements
  that can conflict with poolers.

### Required environment variables

Put these in `backend/.env` locally or in the Render secret store. Never commit
`.env` or paste credentials into source files, issues, or chat.

```dotenv
DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@<pooler-host>:5432/postgres?sslmode=require
ALEMBIC_DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@<pooler-host>:5432/postgres?sslmode=require
```

Production also needs the variables listed in `backend/.env.example`, including
`ENVIRONMENT=production`, strong `SECRET_KEY` / `REFRESH_SECRET_KEY`,
`BACKEND_CORS_ORIGINS` and `BACKEND_TRUSTED_HOSTS` as JSON arrays,
`RATE_LIMIT_ENABLED=true`, `FRONTEND_URL`, `BACKEND_URL`, `SMTP_HOST`,
`SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and
`SMTP_FROM_NAME`.

### Private document storage

Educational PDFs and Office documents are **not** stored in PostgreSQL. They
live in a private Supabase Storage bucket configured with:

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_STORAGE_BUCKET=educational-documents
```

Create the bucket with **Public bucket OFF**. The API reads and writes objects
with the service-role key and streams them through the authenticated
`/api/materials/{id}/download` route; it never exposes a public object URL or
the service-role key. See `docs/deployment.md` for the role matrix and setup
steps. When these variables are empty, local development and tests fall back
to `backend/uploads/materials`; a production process refuses to start without
them.

## Manual Supabase setup

1. Create a project at <https://supabase.com/dashboard>.
   - Name: `hbi-production`
   - Region: closest to the school/users (for Morocco, an EU region is usually
     best).
   - Save the database password in a password manager.
2. Open **Project Settings → Database → Connection string**.
3. Choose **Session pooler** (port `5432`) and copy the full URI.
4. Replace the driver prefix `postgresql://` with `postgresql+psycopg://`.
5. URL-encode the password if it contains special characters.
6. Put the value in `backend/.env` as `DATABASE_URL` and
   `ALEMBIC_DATABASE_URL`. Do not send it in chat or commit it.
7. Verify connectivity before changing the schema:

```bash
cd backend
.venv/bin/python - <<'PY'
from sqlalchemy import create_engine, inspect, text
from app.core.config import settings

url = settings.alembic_database_url or settings.database_url
engine = create_engine(url, connect_args={"prepare_threshold": None})
with engine.connect() as conn:
    row = conn.execute(text(
        "select current_database(), current_user, current_setting('server_version')"
    )).one()
    print("database:", row[0])
    print("user:", row[1])
    print("server_version:", row[2])
    print("tables:", len(inspect(conn).get_table_names()))
    try:
        print("alembic_revision:", conn.execute(text(
            "select version_num from alembic_version"
        )).scalar())
    except Exception:
        print("alembic_revision: not initialized")
PY
```

A new Supabase database should report the expected database/user and
`alembic_revision: not initialized`. If the output names a different database
or shows an unexpected revision, stop and re-check the connection string before
running migrations.

8. Apply migrations and seed the baseline:

```bash
cd backend
.venv/bin/alembic current
.venv/bin/alembic upgrade head
.venv/bin/python -m app.db.seed
```

9. Verify the schema:

```bash
cd backend
.venv/bin/python - <<'PY'
from sqlalchemy import create_engine, inspect, text
from app.core.config import settings
from app.db.base import Base
from app import models  # noqa: F401

url = settings.alembic_database_url or settings.database_url
engine = create_engine(url, connect_args={"prepare_threshold": None})
with engine.connect() as conn:
    actual = set(inspect(conn).get_table_names())
    expected = set(Base.metadata.tables)
    print("tables:", len(actual))
    print("missing:", sorted(expected - actual))
    print("alembic_revision:", conn.execute(text(
        "select version_num from alembic_version"
    )).scalar())
PY
```

Expected: 50 application tables, no missing tables, and the Alembic revision
matches the latest migration in `backend/alembic/versions/`.

## Seed safety

`backend/app/db/seed.py` is idempotent and safe to re-run:

- It creates the six role rows, the site-settings singleton, the five activity
  categories, the canonical subject taxonomy, one academic year, six education
  levels, Baccalaureate branches, and one baseline class per level.
- It inserts only missing rows; it never deletes or overwrites institutional
  content, users, grades, attendance, or uploaded media.
- It backfills canonical level codes and branch requirements for older rows.
- The main `SUPER_ADMIN` is created only when `ADMIN_EMAIL` and `ADMIN_PASSWORD`
  are set; the password is bcrypt-hashed and never hardcoded.
- No demo accounts are created.
- No fake news, events, activities, gallery items, or statistics are seeded.

Take a manual export before the first migration/seed anyway, so there is a
known-good restore point.

## Backups and retention

Supabase Free does not include scheduled backups. Export the database regularly
and store the dump outside Supabase:

```bash
# pg_dump expects a plain postgresql:// URL, not SQLAlchemy's +psycopg driver.
pg_dump "${ALEMBIC_DATABASE_URL/postgresql+psycopg:\/\//postgresql://}" \
  --format=custom --no-owner --no-acl \
  --file="hbi-$(date +%F).dump"
```

Back up uploaded files separately: institution/news images in
`backend/uploads/media` live on the Render disk, and private educational
documents live in the Supabase Storage bucket. Neither is included in a
`pg_dump`; back up the media directory and copy the Storage bucket separately.

## Free-tier limits and failure behaviour

Check the current Supabase pricing page for exact limits. In general, the free
tier is intended for development and small projects:

- Limited database size; inserts may fail when the allowance is exhausted.
- Projects pause after a period of inactivity and must be resumed from the
  dashboard.
- No scheduled backups or point-in-time recovery.
- Shared compute; expect slower cold starts after inactivity.

For a public school portal, monitor database size and activity, export backups,
and keep uploaded media out of PostgreSQL.
