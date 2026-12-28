#!/usr/bin/env bash
# Production start command for Render (and any container host).
#
# Applies pending migrations and runs the idempotent baseline seed before
# serving. Both steps are safe to repeat on every boot: Alembic only applies
# unapplied revisions, and the seed only creates missing baseline rows,
# backfills canonical academic fields, and never overwrites the admin password.
set -euo pipefail

alembic upgrade head
python -m app.db.seed

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
