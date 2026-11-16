"""Applies the versioned SQL migrations of the notification database, each exactly once."""

import logging
import time
from pathlib import Path
from typing import Any

import psycopg

from platform_common.runtime import configure_logging, required_env

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
# Arbitrary constant: the API and the worker start together and must not migrate at once.
ADVISORY_LOCK_ID = 7_316_002
CONNECT_BACKOFF_SECONDS = (1, 2, 4, 8)


def apply_migrations(connection: Any, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations in file-name order, in one transaction. Returns those applied."""
    applied: list[str] = []
    try:
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK_ID,))
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
        )
        done = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
        for path in sorted(directory.glob("*.sql")):
            if path.stem in done:
                continue
            connection.execute(path.read_text(encoding="utf-8"))
            connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
            applied.append(path.stem)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return applied


def main() -> None:
    configure_logging("notification")
    logger = logging.getLogger("notification")
    extra = {"component": "notification", "correlation_id": ""}
    url = required_env("NOTIFICATION_DATABASE_URL")
    for attempt in range(len(CONNECT_BACKOFF_SECONDS) + 1):
        try:
            with psycopg.connect(url, connect_timeout=2) as connection:
                applied = apply_migrations(connection)
            logger.info("migrations applied: %s", ", ".join(applied) or "none", extra=extra)
            return
        except psycopg.OperationalError:
            if attempt == len(CONNECT_BACKOFF_SECONDS):
                raise
            logger.warning("database not reachable, retrying", extra=extra)
            time.sleep(CONNECT_BACKOFF_SECONDS[attempt])


if __name__ == "__main__":
    main()
