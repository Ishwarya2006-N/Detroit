"""Idempotent test-database bootstrap isolating all automated tests to in-memory SQLite."""

import os

from app.database import configure_database_for_url, init_db

_CONFIGURED = False


def ensure_test_database() -> None:
    """Configure an isolated SQLite test database once so tests never mutate PostgreSQL."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    test_url = os.environ.setdefault("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    configure_database_for_url(test_url)
    init_db(force_create_all=True)
    _CONFIGURED = True


ensure_test_database()
