"""Core's own database access (NFR-COM-05).

Every connection has a connect and a statement timeout; connection or timeout failures surface as
DependencyUnavailable, which the app maps to 503.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

# libpq accepts whole seconds only and treats anything below 2 as 2.
CONNECT_TIMEOUT_SECONDS = 2
# Keeps a query inside the 200 ms per-attempt budget of consultation calls (project timeout table).
STATEMENT_TIMEOUT_MS = 150


class DependencyUnavailable(RuntimeError):
    """Core's database cannot be reached or did not answer in time."""


@contextmanager
def connect(url: str) -> Iterator[psycopg.Connection]:
    try:
        connection = psycopg.connect(
            url,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
        )
    except psycopg.OperationalError as error:
        raise DependencyUnavailable("The core database is unavailable.") from error
    try:
        with connection:
            yield connection
    except psycopg.OperationalError as error:  # includes QueryCanceled (statement timeout)
        raise DependencyUnavailable("The core database did not answer in time.") from error
