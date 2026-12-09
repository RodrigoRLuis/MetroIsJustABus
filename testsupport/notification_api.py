"""Helpers for notification's API tests without a database.

The database URL points at a port where nothing listens. An answer other than 503 therefore proves
that the request was decided before any database access.
"""

from typing import Any

from testsupport import contracts

UNREACHABLE = "postgresql://notification_app:unused@127.0.0.1:1/notification_db"
CORRELATION_ID = "api-test"


def send(client: Any, method: str, url: str, body: Any = None, headers: Any = None, **kwargs):
    headers = {"X-Correlation-Id": CORRELATION_ID, **(headers or {})}
    return client.open(url, method=method.upper(), json=body, headers=headers, **kwargs)


def assert_error(response: Any, status: int, code: str, method: str, path: str) -> None:
    """The error code, the request's correlation id, and the contract's schema for this status."""
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code
    assert response.json["error"]["correlation_id"] == CORRELATION_ID
    problems = contracts.validate_response(
        path, method, status, response.json, openapi=contracts.NOTIFICATION_OPENAPI
    )
    assert problems == [], problems
