import json
import uuid
from datetime import datetime, timezone
from typing import Any


def event_envelope(
    event_type: str,
    data: dict[str, Any],
    correlation_id: str,
    producer: str,
    occurred_at: datetime | None = None,
) -> dict[str, Any]:
    """Build an event in the shared envelope; occurred_at defaults to now and is given in UTC."""
    instant = occurred_at or datetime.now(timezone.utc)
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": instant.astimezone(timezone.utc).isoformat(),
        "producer": producer,
        "correlation_id": correlation_id,
        "data": data,
    }


def serialize_event(event: dict[str, Any]) -> bytes:
    return json.dumps(event, separators=(",", ":"), sort_keys=True).encode("utf-8")
