import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

import psycopg

# libpq accepts whole seconds only and treats anything below 2 as 2.
CONNECT_TIMEOUT_SECONDS = 2
# Keeps a query inside the 200 ms per-attempt budget of consultation calls (project timeout table).
STATEMENT_TIMEOUT_MS = 150


class DependencyUnavailable(RuntimeError):
    """A component's own database cannot be reached or did not answer in time (NFR-COM-05)."""


@dataclass(frozen=True)
class DatabaseConfig:
    component: str
    url: str

    @classmethod
    def from_environment(cls, component: str) -> "DatabaseConfig":
        name = f"{component.upper()}_DATABASE_URL"
        value = os.getenv(name)
        if not value:
            raise ValueError(f"Required environment variable {name} is missing")
        return cls(component, value)


@contextmanager
def transaction(connection: object) -> Iterator[object]:
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise


@contextmanager
def connect(
    url: str, component: str, statement_timeout_ms: int = STATEMENT_TIMEOUT_MS
) -> Iterator[psycopg.Connection]:
    """One connection and one transaction: committed on success, rolled back on any error.

    Connection and timeout failures become DependencyUnavailable, which handlers map to 503. The URL
    is never part of the message, because it carries the database password. Callers outside the
    consultation budget, such as an event consumer, pass their own statement timeout.
    """
    try:
        connection = psycopg.connect(
            url,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            options=f"-c statement_timeout={int(statement_timeout_ms)}",
        )
    except psycopg.OperationalError as error:
        raise DependencyUnavailable(f"The {component} database is unavailable.") from error
    try:
        with connection:
            yield connection
    except psycopg.OperationalError as error:  # includes QueryCanceled (statement timeout)
        raise DependencyUnavailable(f"The {component} database did not answer in time.") from error
