"""Disruption reads (FR-INF-07, FR-INF-08; TD-004 to TD-006 of add-passenger-consultation) and staff
writes (FR-DIS-01 to FR-DIS-07; add-disruption-management): no HTTP, no SQL."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any, Protocol

from core.disruptions import effects
from core.disruptions.model import (
    ACTIVE,
    CANCELLATION,
    DELAY,
    DIVERSION,
    PLANNED,
    RESOLVED,
    WITHDRAWN,
    Disruption,
    DisruptionInput,
    InvalidScope,
    Scope,
    WindowInvalid,
)
from core.network.model import ACTIVE as LINE_ACTIVE
from core.schedules.model import WITHDRAWN as TRIP_WITHDRAWN
from core.schedules.model import PlannedTrip
from core.trips.timing import lisbon_day_bounds
from platform_common.auth import Clock


class DisruptionStore(Protocol):
    def open_disruptions(
        self, now: datetime, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[Disruption]: ...

    def timetable_notices(
        self, line_id: uuid.UUID, day: date, day_start: datetime, day_end: datetime
    ) -> list[Disruption]: ...


def derived_status(disruption: Disruption, now: datetime) -> str:
    """TD-005, in this order. A window that ended without a staff action reads as resolved: the
    contract has no `ended` status, and showing it active would tell passengers it still applies."""
    if disruption.withdrawn_at is not None:
        return WITHDRAWN
    if disruption.resolved_at is not None:
        return RESOLVED
    if disruption.ends_at is not None and disruption.ends_at <= now:
        return RESOLVED
    if disruption.starts_at > now:
        return PLANNED
    return ACTIVE


class DisruptionService:
    def __init__(self, store: DisruptionStore, clock: Clock):
        self.store = store
        self.clock = clock

    def _snapshots(self, disruptions: list[Disruption], now: datetime) -> list[dict[str, Any]]:
        return [item.snapshot(derived_status(item, now)) for item in disruptions]

    def list_open(
        self, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        """Active and planned disruptions, optionally by line and by stop (TD-006)."""
        now = self.clock()
        return self._snapshots(self.store.open_disruptions(now, line_id, stop_id), now)

    def notices(self, line_id: uuid.UUID, day: date) -> list[dict[str, Any]]:
        """The timetable's notices of the line on the date (TD-004), each with its status now.
        Resolved ones stay notices over their effective window: a past date shows what happened."""
        day_start, day_end = lisbon_day_bounds(day)
        now = self.clock()
        return self._snapshots(
            self.store.timetable_notices(line_id, day, day_start, day_end), now
        )


# Staff writes (add-disruption-management) -------------------------------------------------------


class ScopeStore(Protocol):
    """Lines and stops as scope validation needs them; `lock` takes the TD-008 locks."""

    def line_statuses(self, line_ids: Sequence[uuid.UUID], lock: bool) -> dict[uuid.UUID, str]: ...

    def stop_statuses(self, stop_ids: Sequence[uuid.UUID], lock: bool) -> dict[uuid.UUID, str]: ...

    def served_stops(self, line_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]: ...


class TripReader(Protocol):
    """The planner's store (core/schedules/repository.py), as matching needs it."""

    def find_trips(self, trip_ids: Sequence[uuid.UUID]) -> list[PlannedTrip]: ...

    def trips_between(
        self, line_ids: Sequence[uuid.UUID], start: datetime, end: datetime | None
    ) -> list[PlannedTrip]: ...

    def stop_times_of(
        self, trip_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[dict[str, Any]]]: ...


def check_window(starts_at: datetime, ends_at: datetime | None) -> None:
    if ends_at is not None and ends_at <= starts_at:
        raise WindowInvalid("ends_at must be after starts_at.")


def check_shape(draft: DisruptionInput) -> None:
    """The declared scope fits the type (FR-DIS-01; TD-008 of add-core-schema-and-contracts)."""
    has_delay = draft.delay_minutes is not None or draft.delay_from_sequence is not None
    if draft.type == DELAY:
        if len(draft.trip_ids) != 1 or draft.line_ids or draft.stops:
            raise InvalidScope("A delay names exactly one trip and no lines or stops.")
        if draft.delay_minutes is None or draft.delay_from_sequence is None:
            raise InvalidScope("A delay needs delay_minutes and delay_from_sequence.")
        return
    if has_delay:
        raise InvalidScope("Only a delay has delay_minutes and delay_from_sequence.")
    if draft.type == CANCELLATION:
        if bool(draft.line_ids) == bool(draft.trip_ids) or draft.stops:
            raise InvalidScope("A cancellation names lines or trips, not both, and no stops.")
        return
    if not draft.line_ids or not draft.stops or draft.trip_ids:
        raise InvalidScope("A diversion names lines and the stops not served, and no trips.")
    stop_ids = [stop_id for stop_id, _ in draft.stops]
    if len(set(stop_ids)) != len(stop_ids):
        raise InvalidScope("Each stop not served is named once.")
    if any(stop_id == alternative for stop_id, alternative in draft.stops):
        raise InvalidScope("An alternative stop differs from the stop it replaces.")


class DisruptionWriter:
    """Registration, preview, update, resolution and withdrawal of disruptions."""

    def __init__(self, store: ScopeStore, trips: TripReader, clock: Clock):
        self.store = store
        self.trips = trips
        self.clock = clock

    def scope(self, draft: DisruptionInput, now: datetime, lock: bool = False) -> Scope:
        """Validate the scope and match the trips it covers now. One function for registration
        (with the TD-008 locks) and preview (without), so they cannot disagree (TD-006)."""
        check_window(draft.starts_at, draft.ends_at)
        check_shape(draft)
        if draft.trips_named:
            return self._named_scope(draft, now, lock)
        return self._line_scope(draft, now, lock)

    def _named_scope(self, draft: DisruptionInput, now: datetime, lock: bool) -> Scope:
        trips = self.trips.find_trips(draft.trip_ids)
        if len(trips) != len(set(draft.trip_ids)):
            raise InvalidScope("Every named trip must exist.")
        line_ids = tuple(sorted({trip.line_id for trip in trips}))
        if lock:
            # TD-008: the lines are read from the trips, locked, then the trips read again.
            self.store.line_statuses(line_ids, lock=True)
            trips = self.trips.find_trips(draft.trip_ids)
        stored = self.trips.stop_times_of([trip.trip_id for trip in trips])
        for trip in trips:
            rows = stored.get(trip.trip_id, [])
            if trip.status == TRIP_WITHDRAWN or not rows or effects.finished(rows, now):
                raise InvalidScope("A named trip must be neither withdrawn nor finished.")
            if draft.type == DELAY and (draft.delay_from_sequence or 0) > len(rows):
                raise InvalidScope("delay_from_sequence must be a stop of the trip.")
        return Scope(line_ids, (), tuple(sorted(trip.trip_id for trip in trips)))

    def _line_scope(self, draft: DisruptionInput, now: datetime, lock: bool) -> Scope:
        line_ids = tuple(sorted(set(draft.line_ids)))
        statuses = self.store.line_statuses(line_ids, lock)
        if any(statuses.get(line_id) != LINE_ACTIVE for line_id in line_ids):
            raise InvalidScope("Every line must exist and be active.")
        if draft.type == DIVERSION:
            served = self.store.served_stops(line_ids)
            for stop_id, _ in draft.stops:
                if not any(stop_id in served.get(line_id, set()) for line_id in line_ids):
                    raise InvalidScope("Each stop not served must be a stop of a named line.")
            alternatives = sorted({alt for _, alt in draft.stops if alt is not None})
            stops = self.store.stop_statuses(alternatives, lock) if alternatives else {}
            if any(stops.get(stop_id) != LINE_ACTIVE for stop_id in alternatives):
                raise InvalidScope("Every alternative stop must exist and be active.")
        candidate = as_disruption(draft, uuid.uuid4(), line_ids, (), now)
        trips = self.trips.trips_between(line_ids, draft.starts_at, draft.ends_at)
        stored = self.trips.stop_times_of([trip.trip_id for trip in trips])
        covered = sorted(
            trip.trip_id for trip in trips
            if stored.get(trip.trip_id)
            and candidate.disruption_id in effects.apply(
                trip, effects.stored_plan(stored[trip.trip_id]), stored[trip.trip_id],
                [candidate], now,
            ).causes
        )
        return Scope(line_ids, tuple(sorted(draft.stops)), tuple(covered))


def as_disruption(
    draft: DisruptionInput,
    disruption_id: uuid.UUID,
    line_ids: tuple[uuid.UUID, ...],
    trip_ids: tuple[uuid.UUID, ...],
    now: datetime,
) -> Disruption:
    """The draft as the effects function sees a stored disruption (TD-005)."""
    return Disruption(
        disruption_id=disruption_id,
        type=draft.type,
        description=draft.description,
        starts_at=draft.starts_at,
        ends_at=draft.ends_at,
        resolved_at=None,
        withdrawn_at=None,
        delay_minutes=draft.delay_minutes,
        delay_from_sequence=draft.delay_from_sequence,
        line_ids=line_ids,
        stop_ids=tuple(sorted(stop_id for stop_id, _ in draft.stops)),
        trip_ids=trip_ids,
        updated_at=now,
        trips_named=draft.trips_named,
        alternatives=tuple(sorted(draft.stops)),
        created_at=now,
    )
