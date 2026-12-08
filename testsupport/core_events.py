"""Core events for notification's consumer tests (add-core-event-consumer).

Events start from the example in their contract, so every test event follows core's schemas unless
a test changes it on purpose.
"""

import copy
import json
import uuid
from datetime import datetime
from typing import Any

from testsupport.contracts import CONTRACTS, load


def core_event(
    event_type: str,
    *,
    version: int = 1,
    event_id: uuid.UUID | None = None,
    occurred_at: datetime | str | None = None,
    data: dict[str, Any] | None = None,
    correlation_id: str = "event-test",
) -> dict[str, Any]:
    document = load(CONTRACTS / "events" / f"{event_type}-v{version}.schema.json")
    event = copy.deepcopy(document["examples"][0])
    event["event_id"] = str(event_id or uuid.uuid4())
    event["correlation_id"] = correlation_id
    if occurred_at is not None:
        event["occurred_at"] = (
            occurred_at if isinstance(occurred_at, str) else occurred_at.isoformat()
        )
    if data is not None:
        event["data"] = data
    return event


def body(event: dict[str, Any]) -> bytes:
    """The message body in core's wire format, as serialize_event writes it, but not validated.

    Since #102, serialize_event refuses an event that breaks its contract. These tests also send
    such events on purpose, to check that the worker rejects them, so the body is built here.
    """
    return json.dumps(event, separators=(",", ":"), sort_keys=True).encode("utf-8")
