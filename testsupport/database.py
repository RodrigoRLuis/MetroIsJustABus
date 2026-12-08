"""Fresh, migrated PostgreSQL databases for integration tests.

Each test gets its own database on the server named by TEST_POSTGRES_URL, a superuser URL that plays
the migration user. The fixed application roles are created on that server once, because roles are
cluster-wide and the migrations grant to them by name.
"""

import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ("core", "ticketing", "notification")
APP_ROLE_PASSWORD = "app_role_test_password"


def require_url(name: str) -> str:
    """Return the service URL, or skip locally / fail in CI when it is missing."""
    value = os.getenv(name)
    if value:
        return value
    message = f"{name} is not set; run integration tests with `make test-integration`"
    if os.getenv("CI") == "true":
        pytest.fail(message, pytrace=False)
    pytest.skip(message)


def replace_url(
    url: str,
    *,
    database: str | None = None,
    user: str | None = None,
    password: str | None = None,
    scheme: str | None = None,
) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc
    if user is not None:
        host = netloc.rsplit("@", 1)[-1]
        netloc = f"{quote(user)}:{quote(password or '')}@{host}"
    path = f"/{database}" if database is not None else parts.path
    return urlunsplit((scheme or parts.scheme, netloc, path, parts.query, parts.fragment))


def migrations_dir(component: str) -> Path:
    return REPO_ROOT / component / "migrations"


def yoyo_command(
    command: str, database_url: str, directory: Path, revision: str | None = None
) -> list[str]:
    """The yoyo CLI call of the migrate services; rollback in batch mode needs --all, or a revision
    to roll back only that migration and the ones after it."""
    if revision is not None:
        extra = ["--revision", revision]
    else:
        extra = ["--all"] if command == "rollback" else []
    return [
        sys.executable,
        "-m",
        "yoyo.scripts.main",
        command,
        "--batch",
        *extra,
        "--no-config-file",
        "--database",
        database_url,
        str(directory),
    ]


def yoyo(
    command: str, database_url: str, directory: Path, revision: str | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        yoyo_command(command, database_url, directory, revision),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def yoyo_popen(command: str, database_url: str, directory: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        yoyo_command(command, database_url, directory),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@dataclass(frozen=True)
class TestDatabase:
    __test__ = False  # not a pytest test class

    component: str
    name: str
    admin_url: str

    @property
    def migration_url(self) -> str:
        return replace_url(self.admin_url, database=self.name, scheme="postgresql+psycopg")

    @property
    def owner_url(self) -> str:
        return replace_url(self.admin_url, database=self.name)

    @property
    def app_url(self) -> str:
        return replace_url(
            self.admin_url,
            database=self.name,
            user=f"{self.component}_app",
            password=APP_ROLE_PASSWORD,
        )

    def migrate(self, directory: Path | None = None) -> subprocess.CompletedProcess[str]:
        return yoyo("apply", self.migration_url, directory or migrations_dir(self.component))

    def rollback(
        self, directory: Path | None = None, revision: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return yoyo(
            "rollback", self.migration_url, directory or migrations_dir(self.component), revision
        )

    def connect_owner(self, **kwargs: object) -> psycopg.Connection:
        return psycopg.connect(self.owner_url, **kwargs)

    def connect_app(self, **kwargs: object) -> psycopg.Connection:
        return psycopg.connect(self.app_url, **kwargs)


def ensure_app_roles(admin_url: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as connection:
        for component in COMPONENTS:
            role = f"{component}_app"
            exists = connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
            ).fetchone()
            if not exists:
                connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(APP_ROLE_PASSWORD)
                    )
                )


class DatabaseFactory:
    def __init__(self, admin_url: str):
        self.admin_url = admin_url
        self.created: list[TestDatabase] = []

    def __call__(self, component: str, migrate: bool = True) -> TestDatabase:
        name = f"test_{component}_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(self.admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        database = TestDatabase(component, name, self.admin_url)
        self.created.append(database)
        if migrate:
            result = database.migrate()
            assert result.returncode == 0, result.stderr
        return database

    def drop_all(self) -> None:
        with psycopg.connect(self.admin_url, autocommit=True) as connection:
            for database in self.created:
                connection.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                        sql.Identifier(database.name)
                    )
                )


def applied_ids(connection: psycopg.Connection) -> list[str]:
    rows = connection.execute("SELECT migration_id FROM _yoyo_migration ORDER BY migration_id")
    return [row[0] for row in rows]


def apply_counts(connection: psycopg.Connection) -> dict[str, int]:
    rows = connection.execute(
        "SELECT migration_id, count(*) FROM _yoyo_log WHERE operation = 'apply' GROUP BY 1"
    )
    return dict(rows.fetchall())


def migration_ids(directory: Path) -> list[str]:
    return sorted(
        path.stem for path in directory.glob("*.sql") if not path.name.endswith(".rollback.sql")
    )


def user_tables(connection: psycopg.Connection) -> set[str]:
    """Tables in public, without yoyo's own tracking tables."""
    rows = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        " AND tablename NOT LIKE '\\_yoyo%' AND tablename <> 'yoyo_lock'"
    )
    return {row[0] for row in rows}


def schema_snapshot(connection: psycopg.Connection) -> tuple[list, list, list, list]:
    columns = connection.execute(
        "SELECT table_name, column_name, data_type, is_nullable, column_default"
        " FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2"
    ).fetchall()
    constraints = connection.execute(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
    ).fetchall()
    indexes = connection.execute(
        "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
        " ORDER BY 1, 2"
    ).fetchall()
    extensions = connection.execute(
        "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql' ORDER BY 1"
    ).fetchall()
    return columns, constraints, indexes, extensions
