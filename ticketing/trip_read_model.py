"""Ticketing's read-only copy of core trips (TD-012, TD-014).

A Trip snapshot, from a core.trip.* event or from backfill, becomes one trip_read_model row. The
row's source_occurred_at is the snapshot's updated_at, so a consumer replaces its copy only with a
newer one.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ticketing.backfill import DependencyUnavailable

REQUIRED_FIELDS = (
    "trip_id", "line_id", "schedule_id", "service_day", "status", "capacity", "updated_at", "stops",
)


class InvalidTripSnapshot(ValueError):
    """The snapshot does not have the shape of contracts/schemas/trip-v1.schema.json."""


@dataclass(frozen=True)
class TripReadModelRow:
    trip_id: str
    payload: dict[str, Any]
    source_occurred_at: datetime


def read_model_row(snapshot: dict[str, Any]) -> TripReadModelRow:
    if not isinstance(snapshot, dict):
        raise InvalidTripSnapshot("trip snapshot must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in snapshot]
    if missing:
        raise InvalidTripSnapshot(f"trip snapshot lacks {', '.join(missing)}")
    capacity = snapshot["capacity"]
    if type(capacity) is not int or capacity < 1:
        raise InvalidTripSnapshot("trip capacity must be a positive integer")
    try:
        trip_id = str(uuid.UUID(snapshot["trip_id"]))
        updated_at = datetime.fromisoformat(snapshot["updated_at"].replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError) as error:
        raise InvalidTripSnapshot("trip_id or updated_at is malformed") from error
    if updated_at.tzinfo is None:
        raise InvalidTripSnapshot("updated_at has no time zone")
    return TripReadModelRow(trip_id, snapshot, updated_at.astimezone(timezone.utc))


def resolve_trip(repository, backfill, trip_id, correlation_id):
    trip = repository.trip(trip_id)
    if trip is not None:
        return trip
    if backfill is None:
        raise DependencyUnavailable("Core backfill is unavailable")
    try:
        snapshot = read_model_row(backfill.get_trip(str(trip_id), correlation_id))
    except InvalidTripSnapshot as error:
        raise DependencyUnavailable("Core returned an invalid trip snapshot") from error
    if snapshot.trip_id != str(trip_id):
        raise DependencyUnavailable("Core returned a different trip")
    return repository.retain_trip(snapshot)
