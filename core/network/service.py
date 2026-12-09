"""Network management rules (FR-NET-01, FR-NET-02, FR-NET-05..07) and the public network reads
(FR-INF-01..03, TD-002 of add-passenger-consultation): no HTTP, no SQL.

Every committed change appends exactly one snapshot event to the outbox and one audit entry in the
same transaction; updates that change nothing and repeated deactivations append neither (TD-009;
TD-002 of add-history-and-audit).
"""

import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

from core.audit.log import AuditRecorder
from core.network.model import (
    ACTIVE,
    InvalidNetworkData,
    Line,
    LineInUse,
    LineNotActive,
    LineNotFound,
    LineStop,
    Stop,
    StopInUse,
    StopNotActive,
    StopNotFound,
)
from core.trips.timing import lisbon_date
from platform_common.auth import Clock
from platform_common.events import event_envelope

CODE_MAX, NAME_MAX = 20, 200
# Stop coordinates are NUMERIC(9, 6): rounding before comparing makes a repeated update a no-op.
COORDINATE_STEP = Decimal("0.000001")
# 24 h: with departures at 00:00-23:59 (FEAT-CORE-04), departure plus travel time never exceeds
# 47:59, the latest stop time a trip can store (TD-008).
MAX_TRAVEL_MINUTES = 1440
# Stop and Line snapshots require coordinates and travel times, a breaking change to the v1 event
# schemas, so every core.stop.* and core.line.* event is written as version 2 (TD-013).
NETWORK_EVENT_VERSION = 2


class NetworkStore(Protocol):
    def limit_lock_wait(self) -> None: ...

    def insert_stop(
        self, name: str, latitude: Decimal, longitude: Decimal, now: datetime
    ) -> Stop: ...

    def lock_stop(self, stop_id: uuid.UUID) -> Stop | None: ...

    def update_stop(
        self, stop_id: uuid.UUID, name: str, latitude: Decimal, longitude: Decimal, now: datetime
    ) -> Stop: ...

    def deactivate_stop(self, stop_id: uuid.UUID, now: datetime) -> Stop: ...

    def stop_in_use(self, stop_id: uuid.UUID, now: datetime) -> bool: ...

    def list_stops(self, status: str | None) -> list[Stop]: ...

    def find_stop(self, stop_id: uuid.UUID) -> Stop | None: ...

    def search_stops(self, name: str) -> list[Stop]: ...

    def active_lines_serving(self, stop_id: uuid.UUID) -> list[uuid.UUID]: ...

    def share_lock_stops(self, stop_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]: ...

    def insert_line(self, code: str, name: str, now: datetime) -> uuid.UUID: ...

    def lock_line(self, line_id: uuid.UUID) -> Line | None: ...

    def find_line(self, line_id: uuid.UUID) -> Line: ...

    def find_line_or_none(self, line_id: uuid.UUID) -> Line | None: ...

    def update_line(self, line_id: uuid.UUID, name: str, now: datetime) -> None: ...

    def replace_line_stops(self, line_id: uuid.UUID, stops: tuple[LineStop, ...]) -> None: ...

    def deactivate_line(self, line_id: uuid.UUID, now: datetime) -> None: ...

    def line_in_use(self, line_id: uuid.UUID, now: datetime) -> bool: ...

    def list_lines(self, status: str | None) -> list[Line]: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


class TripRecompute(Protocol):
    """The trip planner of core/schedules, as the network service needs it (TD-003 of
    add-schedules-and-trips)."""

    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None = None) -> None: ...

    def recompute_line(self, line_id: uuid.UUID, now: datetime, correlation_id: str) -> None: ...


def trimmed(field: str, value: str, maximum: int) -> str:
    text = value.strip()
    if not text:
        raise InvalidNetworkData(f"{field} must not be blank.")
    if len(text) > maximum:
        raise InvalidNetworkData(f"{field} must be at most {maximum} characters.")
    return text


def coordinate(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(COORDINATE_STEP, rounding=ROUND_HALF_UP)


def sequence(stops: list[tuple[uuid.UUID, Any]]) -> tuple[LineStop, ...]:
    """TD-004: a stop twice in a row is rejected; circular and out-and-back repeats are not.
    TD-008: travel_minutes is an integer, 0 at the first stop, never decreasing and at most
    MAX_TRAVEL_MINUTES; equal values are two stops reached in the same minute."""
    result: list[LineStop] = []
    for stop_id, minutes in stops:
        # bool is an int in Python, but true is not a travel time.
        if not isinstance(minutes, int) or isinstance(minutes, bool):
            raise InvalidNetworkData("travel_minutes must be an integer.")
        if not result and minutes != 0:
            raise InvalidNetworkData("travel_minutes of the first stop must be 0.")
        if result and stop_id == result[-1].stop_id:
            raise InvalidNetworkData("stops must not name the same stop twice in a row.")
        if result and minutes < result[-1].travel_minutes:
            raise InvalidNetworkData("travel_minutes must not decrease along the stops.")
        if minutes > MAX_TRAVEL_MINUTES:
            raise InvalidNetworkData(f"travel_minutes must be at most {MAX_TRAVEL_MINUTES}.")
        result.append(LineStop(stop_id, minutes))
    return tuple(result)


class NetworkService:
    def __init__(
        self,
        store: NetworkStore,
        clock: Clock,
        outbox: EventOutbox,
        trips: TripRecompute,
        audit: AuditRecorder | None = None,
    ):
        # Reads need no audit; every write asserts one (TD-005 of add-history-and-audit).
        self.store = store
        self.clock = clock
        self.outbox = outbox
        self.trips = trips
        self.audit = audit

    def _changed(
        self, entity: str, action: str, snapshot: dict[str, Any], at: datetime, cid: str
    ) -> None:
        """The committed change's event and its audit entry, with the same snapshot and instant."""
        assert self.audit is not None
        self.outbox.append(
            event_envelope(
                f"core.{entity}.{action}",
                snapshot,
                cid,
                "core",
                occurred_at=at,
                event_version=NETWORK_EVENT_VERSION,
            )
        )
        self.audit.record(entity, snapshot[f"{entity}_id"], action, snapshot, at, cid)

    # Stops -------------------------------------------------------------------------------------

    def create_stop(
        self, name: str, latitude: float, longitude: float, correlation_id: str
    ) -> Stop:
        now = self.clock()
        stop = self.store.insert_stop(
            trimmed("name", name, NAME_MAX), coordinate(latitude), coordinate(longitude), now
        )
        self._changed("stop", "created", stop.snapshot(), now, correlation_id)
        return stop

    def _locked_stop(self, stop_id: uuid.UUID) -> Stop:
        stop = self.store.lock_stop(stop_id)
        if stop is None:
            raise StopNotFound()
        return stop

    def update_stop(
        self, stop_id: uuid.UUID, changes: dict[str, Any], correlation_id: str
    ) -> Stop:
        name = trimmed("name", changes["name"], NAME_MAX) if "name" in changes else None
        self.store.limit_lock_wait()
        current = self._locked_stop(stop_id)
        if current.status != ACTIVE:
            raise StopNotActive()
        new = (
            name if name is not None else current.name,
            coordinate(changes.get("latitude", current.latitude)),
            coordinate(changes.get("longitude", current.longitude)),
        )
        if new == (current.name, current.latitude, current.longitude):
            return current
        now = self.clock()
        stop = self.store.update_stop(stop_id, *new, now)
        self._changed("stop", "updated", stop.snapshot(), now, correlation_id)
        return stop

    def deactivate_stop(self, stop_id: uuid.UUID, correlation_id: str) -> Stop:
        self.store.limit_lock_wait()
        current = self._locked_stop(stop_id)
        if current.status != ACTIVE:
            return current
        now = self.clock()
        # Checked after the row lock, so a concurrent line write naming the stop is committed or
        # still waiting for it (TD-007).
        if self.store.stop_in_use(stop_id, now):
            raise StopInUse()
        stop = self.store.deactivate_stop(stop_id, now)
        self._changed("stop", "deactivated", stop.snapshot(), now, correlation_id)
        return stop

    def list_stops(self, status: str | None) -> list[Stop]:
        return self.store.list_stops(status)

    # Lines -------------------------------------------------------------------------------------

    def _require_active_stops(self, stops: tuple[LineStop, ...]) -> None:
        statuses = self.store.share_lock_stops([stop.stop_id for stop in stops])
        if any(statuses.get(stop.stop_id) != ACTIVE for stop in stops):
            raise StopNotActive()

    def create_line(
        self, code: str, name: str, stops: list[tuple[uuid.UUID, Any]], correlation_id: str
    ) -> Line:
        code, name = trimmed("code", code, CODE_MAX), trimmed("name", name, NAME_MAX)
        line_stops = sequence(stops)
        # Also bounds the wait on the code's unique index behind a concurrent create (TD-012).
        self.store.limit_lock_wait()
        self._require_active_stops(line_stops)
        now = self.clock()
        line_id = self.store.insert_line(code, name, now)
        self.store.replace_line_stops(line_id, line_stops)
        line = self.store.find_line(line_id)
        self._changed("line", "created", line.snapshot(), now, correlation_id)
        return line

    def update_line(
        self, line_id: uuid.UUID, changes: dict[str, Any], correlation_id: str
    ) -> Line:
        # No code: it is fixed at creation (TD-011).
        name = trimmed("name", changes["name"], NAME_MAX) if "name" in changes else None
        stops = sequence(changes["stops"]) if "stops" in changes else None
        self.store.limit_lock_wait()
        current = self.store.lock_line(line_id)
        if current is None:
            raise LineNotFound()
        if current.status != ACTIVE:
            raise LineNotActive()
        name = name if name is not None else current.name
        stops = stops if stops is not None else current.stops
        # Travel times count: a change of travel times only is an update (TD-008).
        stops_changed = stops != current.stops
        if not stops_changed and name == current.name:
            return current
        if stops_changed:
            self._require_active_stops(stops)
            # The trips the recompute may change are locked before now is read (TD-007 of
            # add-schedules-and-trips); the day read first is never later than now's.
            self.trips.lock_trips(line_id, lisbon_date(self.clock()))
        now = self.clock()
        self.store.update_line(line_id, name, now)
        if stops_changed:
            self.store.replace_line_stops(line_id, stops)
            # Under the line's lock and in its transaction, so every trip that has not started
            # matches the committed line; a rename recomputes nothing (TD-003, TD-004 of
            # add-schedules-and-trips).
            self.trips.recompute_line(line_id, now, correlation_id)
        line = self.store.find_line(line_id)
        self._changed("line", "updated", line.snapshot(), now, correlation_id)
        return line

    def deactivate_line(self, line_id: uuid.UUID, correlation_id: str) -> Line:
        self.store.limit_lock_wait()
        current = self.store.lock_line(line_id)
        if current is None:
            raise LineNotFound()
        if current.status != ACTIVE:
            return current
        now = self.clock()
        # Schedules and trips are kept: staff withdraw schedules first (TD-002).
        if self.store.line_in_use(line_id, now):
            raise LineInUse()
        self.store.deactivate_line(line_id, now)
        line = self.store.find_line(line_id)
        self._changed("line", "deactivated", line.snapshot(), now, correlation_id)
        return line

    def list_lines(self, status: str | None) -> list[Line]:
        return self.store.list_lines(status)

    # Public reads (FR-INF-01..03) -------------------------------------------------------------
    # Deactivated items are readable by id, because past trips, tickets and notifications link to
    # them, and never listed (TD-002 of add-passenger-consultation).

    def public_lines(self) -> list[Line]:
        return self.store.list_lines(ACTIVE)

    def public_line(self, line_id: uuid.UUID) -> Line:
        line = self.store.find_line_or_none(line_id)
        if line is None:
            raise LineNotFound()
        return line

    def public_stops(self, name: str | None) -> list[Stop]:
        return self.store.search_stops(name) if name is not None else self.store.list_stops(ACTIVE)

    def public_stop(self, stop_id: uuid.UUID) -> tuple[Stop, list[uuid.UUID]]:
        """The stop and the ids of the active lines serving it. A deactivated stop has none: an
        active line never holds a deactivated stop (FEAT-CORE-03), so there is nothing to ask."""
        stop = self.store.find_stop(stop_id)
        if stop is None:
            raise StopNotFound()
        if stop.status != ACTIVE:
            return stop, []
        return stop, self.store.active_lines_serving(stop_id)
