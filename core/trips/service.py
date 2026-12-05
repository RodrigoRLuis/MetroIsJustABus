"""Trip snapshots (TD-012, TD-014): no HTTP, no SQL."""

import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from core.trips.model import Position, TripFilter


class TripNotFound(LookupError):
    """No trip with the requested id."""


class TripStore(Protocol):
    def find_trip(self, trip_id: uuid.UUID) -> dict[str, Any] | None: ...

    def find_trips(
        self, filters: TripFilter, after: Position | None, limit: int
    ) -> list[dict[str, Any]]: ...

    def stops_of(self, trip_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]: ...


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def local_time(local_minutes: int) -> str:
    # Minutes after the service day's local midnight; may pass 24:00 (TD-006).
    return f"{local_minutes // 60:02d}:{local_minutes % 60:02d}"


def snapshot(trip: dict[str, Any], stops: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "trip_id": str(trip["id"]),
        "line_id": str(trip["line_id"]),
        "schedule_id": str(trip["schedule_id"]),
        "service_day": trip["service_day"].isoformat(),
        "status": trip["status"],
        "capacity": trip["capacity"],
        "updated_at": utc(trip["updated_at"]),
        "stops": [
            {
                "sequence": stop["sequence"],
                "stop_id": str(stop["stop_id"]),
                "local_time": local_time(stop["local_minutes"]),
                "scheduled_at": utc(stop["scheduled_at"]),
                "expected_at": utc(stop["expected_at"]),
                "not_served": stop["not_served"],
                "alternative_stop_id": (
                    str(stop["alternative_stop_id"]) if stop["alternative_stop_id"] else None
                ),
            }
            for stop in sorted(stops, key=lambda stop: stop["sequence"])
        ],
    }


class TripService:
    def __init__(self, store: TripStore):
        self.store = store

    def get_trip(self, trip_id: uuid.UUID) -> dict[str, Any]:
        trip = self.store.find_trip(trip_id)
        if trip is None:
            raise TripNotFound(str(trip_id))
        return snapshot(trip, self.store.stops_of([trip["id"]]).get(trip["id"], []))

    def list_trips(
        self, filters: TripFilter, after: Position | None, limit: int
    ) -> tuple[list[dict[str, Any]], Position | None]:
        """Return one page of snapshots and the position after it, or None on the last page."""
        rows = self.store.find_trips(filters, after, limit + 1)
        page, has_more = rows[:limit], len(rows) > limit
        stops = self.store.stops_of([row["id"] for row in page])
        items = [snapshot(row, stops.get(row["id"], [])) for row in page]
        last = page[-1] if has_more else None
        return items, Position(last["updated_at"], last["id"]) if last else None
