"""Trip snapshots (TD-012, TD-014), the capacity override (FR-OCC-01; TD-004, TD-009 of
add-schedules-and-trips), the next departures at a stop (FR-INF-06; TD-007 of
add-passenger-consultation) and projected trips, those the rolling window has not stored yet
(FR-INF-05; TD-004, TD-005 of add-rolling-trip-generation): no HTTP, no SQL."""

import heapq
import itertools
import uuid
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Protocol

from core.audit.log import AuditRecorder
from core.network.model import ACTIVE, Stop, StopNotFound
from core.trips.model import Position, ProjectedPosition, ProjectedTrip, TripFilter
from core.trips.timing import lisbon_date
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

    def departures(
        self, stop_id: uuid.UUID, start: datetime, limit: int
    ) -> list[dict[str, Any]]: ...

    def projection_lines(
        self, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[uuid.UUID]: ...


class TripProjection(Protocol):
    """The trip planner of core/schedules, as the projected list needs it (TD-004 of
    add-rolling-trip-generation): the same code that generates trips when their day enters the
    window, so a projected trip and the trip generated later cannot disagree."""

    def window_end(self, now: datetime) -> date: ...

    def project(
        self, line_id: uuid.UUID, first: date, last: date, now: datetime
    ) -> Iterator[tuple[date, list[ProjectedTrip]]]: ...


# Before every projected trip of its day: the position of a page that holds no projected trip yet.
START_OF_DAY = -1
NO_ID = uuid.UUID(int=0)


class StopReader(Protocol):
    """The network repository of core/network, as the departures need it."""

    def find_stop(self, stop_id: uuid.UUID) -> Stop | None: ...


def local_time(local_minutes: int) -> str:
    # Minutes after the service day's local midnight; may pass 24:00 (TD-006).
    return f"{local_minutes // 60:02d}:{local_minutes % 60:02d}"


def optional_id(value: uuid.UUID | None) -> str | None:
    return str(value) if value else None


def departure(row: dict[str, Any]) -> dict[str, Any]:
    """Departure of core-v1.yaml: not_served and alternative_stop_id as stored (TD-008 of
    add-passenger-consultation)."""
    return {
        "trip_id": str(row["trip_id"]),
        "line_id": str(row["line_id"]),
        "sequence": row["sequence"],
        "local_time": local_time(row["local_minutes"]),
        "scheduled_at": utc(row["scheduled_at"]),
        "expected_at": utc(row["expected_at"]),
        "status": row["status"],
        "not_served": row["not_served"],
        "alternative_stop_id": optional_id(row["alternative_stop_id"]),
    }


def trip_stops(stops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "sequence": stop["sequence"],
            "stop_id": str(stop["stop_id"]),
            "local_time": local_time(stop["local_minutes"]),
            "scheduled_at": utc(stop["scheduled_at"]),
            "expected_at": utc(stop["expected_at"]),
            "not_served": stop["not_served"],
            "alternative_stop_id": optional_id(stop["alternative_stop_id"]),
        }
        for stop in sorted(stops, key=lambda stop: stop["sequence"])
    ]


def snapshot(trip: dict[str, Any], stops: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "trip_id": str(trip["id"]),
        "line_id": str(trip["line_id"]),
        "schedule_id": str(trip["schedule_id"]),
        "service_day": trip["service_day"].isoformat(),
        "status": trip["status"],
        "capacity": trip["capacity"],
        "updated_at": utc(trip["updated_at"]),
        "stops": trip_stops(stops),
    }


def projected_item(trip: ProjectedTrip) -> dict[str, Any]:
    """ProjectedTrip of core-v1.yaml: no trip_id and no updated_at, since it is not stored."""
    return {
        "projected": True,
        "line_id": str(trip.line_id),
        "schedule_id": str(trip.schedule_id),
        "schedule_trip_id": str(trip.schedule_trip_id),
        "service_day": trip.service_day.isoformat(),
        "status": trip.status,
        "capacity": trip.capacity,
        "stops": trip_stops(trip.stops),
    }


def projected_key(trip: ProjectedTrip) -> tuple[date, int, uuid.UUID, uuid.UUID]:
    position = trip.position()
    return (
        position.service_day, position.departure_minutes, position.line_id,
        position.schedule_trip_id,
    )


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


class TripService:
    def __init__(
        self,
        store: TripStore,
        clock: Clock | None = None,
        outbox: EventOutbox | None = None,
        stops: StopReader | None = None,
        audit: AuditRecorder | None = None,
        projection: TripProjection | None = None,
    ):
        # The trip reads need neither clock nor outbox; only the departures read stops; only the
        # capacity override records an audit entry (TD-005 of add-history-and-audit); only the list
        # with include_projected projects trips.
        self.store = store
        self.clock = clock
        self.outbox = outbox
        self.stops = stops
        self.audit = audit
        self.projection = projection

    def get_trip(self, trip_id: uuid.UUID) -> dict[str, Any]:
        trip = self.store.find_trip(trip_id)
        if trip is None:
            raise TripNotFound(str(trip_id))
        return snapshot(trip, self.store.stops_of([trip["id"]]).get(trip["id"], []))

    def list_trips(
        self, filters: TripFilter, after: Position | ProjectedPosition | None, limit: int
    ) -> tuple[list[dict[str, Any]], Position | ProjectedPosition | None]:
        """Return one page and the position after it, or None on the last page. With
        include_projected, the stored trips of the requested days within the window come first,
        then the projected trips of the requested days from today, under one limit (TD-005 of
        add-rolling-trip-generation). The projected part reads stored trips after the stored part
        does, so a trip committed in between is left out of both rather than listed twice. The
        caller has checked that service_day_to is given."""
        if not filters.include_projected:
            return self._stored(filters, after, limit)
        assert self.clock is not None and self.projection is not None
        assert filters.service_day_to is not None
        now = self.clock()
        end = self.projection.window_end(now)
        items: list[dict[str, Any]] = []
        if not isinstance(after, ProjectedPosition):
            within = replace(filters, service_day_to=min(filters.service_day_to, end))
            items, position = self._stored(within, after, limit)
            if position is not None:
                return items, position
        first = max(filters.service_day_from or date.min, lisbon_date(now))
        room = limit - len(items)
        start = after if isinstance(after, ProjectedPosition) else None
        projected = self._projected(filters, first, start, room + 1, now)
        page = projected[:room]
        items.extend(projected_item(trip) for trip in page)
        if len(projected) <= room:
            return items, None
        if page:
            return items, page[-1].position()
        # The stored trips filled the page: the next one starts before the first projected trip.
        return items, ProjectedPosition(first, START_OF_DAY, NO_ID, NO_ID)

    def _stored(
        self, filters: TripFilter, after: Position | None, limit: int
    ) -> tuple[list[dict[str, Any]], Position | None]:
        rows = self.store.find_trips(filters, after, limit + 1)
        page, has_more = rows[:limit], len(rows) > limit
        stops = self.store.stops_of([row["id"] for row in page])
        items = [snapshot(row, stops.get(row["id"], [])) for row in page]
        last = page[-1] if has_more else None
        return items, Position(last["updated_at"], last["id"]) if last else None

    def _projected(
        self,
        filters: TripFilter,
        first: date,
        after: ProjectedPosition | None,
        wanted: int,
        now: datetime,
    ) -> list[ProjectedTrip]:
        """Up to `wanted` projected trips after the position, in the documented order. The lines
        of the filter are read once; their days are merged in order and computed only until
        enough trips are found."""
        assert self.projection is not None and filters.service_day_to is not None
        if after is not None:
            first = max(first, after.service_day)
        last = filters.service_day_to
        if first > last:
            return []
        lines = self.store.projection_lines(filters.line_id, filters.stop_id)
        merged = heapq.merge(
            *(self.projection.project(line_id, first, last, now) for line_id in lines),
            key=lambda entry: entry[0],
        )
        floor = (
            (after.service_day, after.departure_minutes, after.line_id, after.schedule_trip_id)
            if after else None
        )
        found: list[ProjectedTrip] = []
        for _, entries in itertools.groupby(merged, key=lambda entry: entry[0]):
            day = sorted((trip for _, trips in entries for trip in trips), key=projected_key)
            found.extend(trip for trip in day if floor is None or projected_key(trip) > floor)
            if len(found) >= wanted:
                break
        return found[:wanted]

    def departures(
        self, stop_id: uuid.UUID, start: datetime | None, limit: int
    ) -> list[dict[str, Any]]:
        """What is running at the stop from `start`, by default now (TD-007 of
        add-passenger-consultation). A deactivated stop has none: nothing runs there (TD-002)."""
        assert self.clock is not None and self.stops is not None
        stop = self.stops.find_stop(stop_id)
        if stop is None:
            raise StopNotFound()
        if stop.status != ACTIVE:
            return []
        rows = self.store.departures(stop_id, start or self.clock(), limit)
        return [departure(row) for row in rows]

    def override_capacity(
        self, trip_id: uuid.UUID, capacity: int, correlation_id: str
    ) -> dict[str, Any]:
        """TD-009: only a scheduled trip that has not started (first stop's expected_at after
        now, TD-004) takes a new capacity; the same capacity again changes nothing, and writes
        neither an event nor an audit entry."""
        assert self.clock is not None and self.outbox is not None and self.audit is not None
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
            self.audit.record(
                "trip", trip_id, "capacity_overridden", updated, now, correlation_id
            )
            return updated
        return self.get_trip(trip_id)
