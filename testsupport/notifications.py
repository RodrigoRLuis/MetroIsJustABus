"""Stored notifications for tests (add-notification-history).

No application code writes notifications until delivery (#44), so tests insert rows through the
application role, the role that delivery will use.
"""

import uuid
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from testsupport.contracts import CONTRACTS, load

INSERT_NOTIFICATION = (
    "INSERT INTO notifications"
    " (account_id, event_id, event_type, change_type, event_version, occurred_at, delivered_at,"
    " snapshot)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id"
)


def event_example(change_type: str, version: int = 1) -> dict[str, Any]:
    """The example event of a core event contract, so test snapshots always match core's schemas."""
    return load(CONTRACTS / "events" / f"{change_type}-v{version}.schema.json")["examples"][0]


def trip_past_midnight() -> dict[str, Any]:
    """The trip example of trip-v1: service day 2026-10-24 with a stop at local time 24:35."""
    return load(CONTRACTS / "schemas" / "trip-v1.schema.json")["examples"][0]


def insert_notification(
    connection: Any,
    account_id: uuid.UUID,
    delivered_at: datetime,
    change_type: str = "core.trip.delayed",
    event_type: str = "delay",
    event_id: uuid.UUID | None = None,
    snapshot: dict[str, Any] | None = None,
    version: int = 1,
) -> uuid.UUID:
    event = event_example(change_type, version)
    row = connection.execute(
        INSERT_NOTIFICATION,
        (
            account_id,
            event_id or uuid.uuid4(),
            event_type,
            change_type,
            event["event_version"],
            event["occurred_at"],
            delivered_at,
            Jsonb(event["data"] if snapshot is None else snapshot),
        ),
    ).fetchone()
    return row[0]
