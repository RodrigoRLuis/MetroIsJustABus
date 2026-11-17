"""Apply Ticketing's versioned SQL files, including upgrades on existing volumes."""

import hashlib
from pathlib import Path

import psycopg

from platform_common.db import DatabaseConfig

MIGRATIONS = Path(__file__).with_name("migrations")
LOCK_ID = 742384019


def migrate(database_url, directory=MIGRATIONS):
    paths = sorted(Path(directory).glob("[0-9][0-9][0-9]_*.sql"))
    versions = [int(path.name.split("_")[0]) for path in paths]
    if not paths or len(set(versions)) != len(versions):
        raise ValueError("Missing migrations or duplicate migration versions")
    with psycopg.connect(
        database_url,
        autocommit=True,
        connect_timeout=2,
        options="-c statement_timeout=15000 -c lock_timeout=5000",
    ) as connection:
        connection.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            connection.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                filename TEXT NOT NULL UNIQUE,
                checksum TEXT NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )""")
            applied = {
                row[0]: row[1:]
                for row in connection.execute(
                    "SELECT version, filename, checksum FROM schema_migrations"
                ).fetchall()
            }
            if set(applied) - set(versions):
                raise ValueError("Database has migrations absent from this release")
            count = 0
            for version, path in zip(versions, paths):
                content = path.read_bytes()
                checksum = hashlib.sha256(content).hexdigest()
                if version in applied:
                    if applied[version] != (path.name, checksum):
                        raise ValueError(f"Migration checksum drift: {path.name}")
                    continue
                with connection.transaction():
                    connection.execute(content.decode("utf-8"))
                    connection.execute(
                        "INSERT INTO schema_migrations(version, filename, checksum) "
                        "VALUES (%s, %s, %s)",
                        (version, path.name, checksum),
                    )
                count += 1
            return count
        finally:
            connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))


if __name__ == "__main__":
    try:
        migrate(DatabaseConfig.from_environment("ticketing").url)
    except (psycopg.Error, ValueError):
        raise SystemExit(
            "Ticketing migration failed; inspect schema and migration checksums"
        ) from None
