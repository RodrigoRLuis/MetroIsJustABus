"""Trip snapshots (TD-012, TD-014) and the capacity override (FR-OCC-01; TD-004, TD-009 of
add-schedules-and-trips): no HTTP, no SQL."""

import uuid
from typing import Any, Protocol

from core.trips.model import Position, TripFilter
from platform_common.auth import Clock
from platform_common.events import event_envelope
from platform_common.runtime import utc_instant as utc


class TripNotFound(LookupError):
    """No trip with the requested id."""


class TripStateInvalid(Exception):
    """The trip is withdrawn or cancelled, or has started, so it is no longer changed (422)."""


class TripStore(Protocol):
    def find_trip(self, trip_id: uuid.UUID) -> dict[str, Any] | None: ...

    def lock_trip(self, trip_id: uuid.UUID) -> dict[str, Any] | None: ...

    def set_capacity(self, trip_id: uuid.UUID, capacity: int, now: Any) -> None: ...

    def find_trips(
        self, filters: TripFilter, after: Position | None, limit: int
    ) -> list[dict[str, Any]]: ...

    def stops_of(self, trip_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]: ...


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


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


class TripService:
    def __init__(
        self, store: TripStore, clock: Clock | None = None, outbox: EventOutbox | None = None
    ):
        # The read endpoints need neither clock nor outbox.
        self.store = store
        self.clock = clock
        self.outbox = outbox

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

    def override_capacity(
        self, trip_id: uuid.UUID, capacity: int, correlation_id: str
    ) -> dict[str, Any]:
        """TD-009: only a scheduled trip that has not started (first stop's expected_at after
        now, TD-004) takes a new capacity; the same capacity again changes nothing."""
        assert self.clock is not None and self.outbox is not None
        trip = self.store.lock_trip(trip_id)
        if trip is None:
            raise TripNotFound(str(trip_id))
        now = self.clock()
        first_expected_at = trip["first_expected_at"]
        if trip["status"] != "scheduled" or first_expected_at is None or first_expected_at <= now:
            raise TripStateInvalid()
        if capacity != trip["capacity"]:
            self.store.set_capacity(trip_id, capacity, now)
            updated = self.get_trip(trip_id)
            self.outbox.append(
                event_envelope("core.trip.updated", updated, correlation_id, "core",
                               occurred_at=now)
            )
            return updated
        return self.get_trip(trip_id)
