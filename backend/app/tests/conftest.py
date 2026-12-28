"""Hermetic test environment.

Tests must never require a running database, a .env file or real secrets.
Required settings are injected before the app is imported unless the
operator has already provided them through the environment.
"""

from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://placeholder:placeholder@db.invalid:5432/placeholder")
os.environ.setdefault("SECRET_KEY", "test-access-secret")
os.environ.setdefault("REFRESH_SECRET_KEY", "test-refresh-secret")
os.environ.setdefault("ENVIRONMENT", "test")
