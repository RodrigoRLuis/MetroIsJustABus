"""Disruption reads (FR-INF-07, FR-INF-08; TD-004 to TD-006 of add-passenger-consultation) and staff
writes (FR-DIS-01 to FR-DIS-07; add-disruption-management): no HTTP, no SQL."""

import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Protocol

from core.audit.log import AuditRecorder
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
    DisruptionClosed,
    DisruptionInput,
    DisruptionNotFound,
    IdempotencyConflict,
    InvalidScope,
    Position,
    Scope,
    StaffFilter,
    WindowInvalid,
)
from core.network.model import ACTIVE as LINE_ACTIVE
from core.schedules.model import WITHDRAWN as TRIP_WITHDRAWN
from core.schedules.model import PlannedTrip
from core.trips.timing import lisbon_day_bounds
from platform_common.auth import Clock
from platform_common.events import event_envelope

DISRUPTION_EVENT_VERSION = 1


class DisruptionStore(Protocol):
    def open_disruptions(
        self, now: datetime, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[Disruption]: ...

    def timetable_notices(
        self, line_id: uuid.UUID, day: date, day_start: datetime, day_end: datetime
    ) -> list[Disruption]: ...

    def staff_disruptions(
        self, filters: StaffFilter, now: datetime, after: Position | None, limit: int
    ) -> list[Disruption]: ...

    def find(self, disruption_id: uuid.UUID) -> Disruption | None: ...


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

    def list_for_staff(
        self, filters: StaffFilter, after: Position | None, limit: int
    ) -> tuple[list[dict[str, Any]], Position | None]:
        """One page of disruptions in any status (TD-012 to TD-014), and the position after it,
        or None on the last page. One row more than the page tells whether another page exists."""
        now = self.clock()
        rows = self.store.staff_disruptions(filters, now, after, limit + 1)
        page = rows[:limit]
        last = page[-1] if len(rows) > limit else None
        position = Position(last.starts_at, last.disruption_id) if last else None
        return self._snapshots(page, now), position

    def get_for_staff(self, disruption_id: uuid.UUID) -> dict[str, Any]:
        """One disruption in any status, with every trip it ever affected."""
        found = self.store.find(disruption_id)
        if found is None:
            raise DisruptionNotFound()
        return found.snapshot(derived_status(found, self.clock()))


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


class WriteStore(ScopeStore, Protocol):
    """The disruption repository's writes (core/disruptions/repository.py)."""

    def limit_lock_wait(self) -> None: ...

    def insert_disruption(
        self,
        draft: DisruptionInput,
        now: datetime,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> uuid.UUID | None: ...

    def find_by_key(self, idempotency_key: str) -> tuple[uuid.UUID, str]: ...

    def insert_scope(self, disruption_id: uuid.UUID, scope: Scope) -> None: ...

    def find(self, disruption_id: uuid.UUID) -> Disruption | None: ...

    def lock(self, disruption_id: uuid.UUID) -> Disruption | None: ...

    def link_trips(self, disruption_id: uuid.UUID, trip_ids: Sequence[uuid.UUID]) -> None: ...

    def update_disruption(
        self, disruption_id: uuid.UUID, changes: dict[str, Any], now: datetime
    ) -> None: ...


class TripRebuild(Protocol):
    def rebuild(
        self,
        trip_ids: Sequence[uuid.UUID],
        cause_disruption_id: uuid.UUID,
        now: datetime,
        correlation_id: str,
    ) -> None: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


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
    """Registration, preview, update, resolution and withdrawal of disruptions. Each committed
    change writes its event and one audit entry; a replayed key, an unchanged update and the
    preview write neither (TD-002 of add-history-and-audit)."""

    def __init__(
        self,
        store: WriteStore,
        trips: TripReader,
        clock: Clock,
        planner: TripRebuild | None = None,
        outbox: EventOutbox | None = None,
        audit: AuditRecorder | None = None,
    ):
        self.store = store
        self.trips = trips
        self.clock = clock
        self.planner = planner
        self.outbox = outbox
        self.audit = audit

    def preview(self, draft: DisruptionInput) -> dict[str, Any]:
        """The scope a registration would have now, without a lock or a write (TD-006)."""
        return self.scope(draft, self.clock()).preview()

    def register(
        self,
        draft: DisruptionInput,
        idempotency_key: str | None,
        request_hash: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Store the disruption, link and rebuild its trips, write core.disruption.registered.

        TD-009: the row goes in first, so a request repeating a key waits for the first one and
        then answers with its result, or 409 when the body differs. The shape is checked before,
        because it depends on the body alone: a repeat with the same body is never rejected by it.
        """
        assert self.planner is not None and self.outbox is not None
        self.store.limit_lock_wait()
        now = self.clock()
        check_window(draft.starts_at, draft.ends_at)
        check_shape(draft)
        disruption_id = self.store.insert_disruption(draft, now, idempotency_key, request_hash)
        if disruption_id is None:
            assert idempotency_key is not None
            stored_id, stored_hash = self.store.find_by_key(idempotency_key)
            if stored_hash != request_hash:
                raise IdempotencyConflict()
            return self._snapshot(stored_id, now)
        scope = self.scope(draft, now, lock=True)
        self.store.insert_scope(disruption_id, scope)
        self.planner.rebuild(scope.trip_ids, disruption_id, now, correlation_id)
        snapshot = self._snapshot(disruption_id, now)
        self._changed("registered", snapshot, now, correlation_id)
        return snapshot

    def _snapshot(self, disruption_id: uuid.UUID, now: datetime) -> dict[str, Any]:
        found = self.store.find(disruption_id)
        assert found is not None
        return found.snapshot(derived_status(found, now))

    def _changed(self, action: str, snapshot: dict[str, Any], now: datetime, cid: str) -> None:
        """The committed change's event and its audit entry, with the same snapshot and instant."""
        assert self.outbox is not None and self.audit is not None
        self.outbox.append(
            event_envelope(
                f"core.disruption.{action}", snapshot, cid, "core", occurred_at=now,
                event_version=DISRUPTION_EVENT_VERSION,
            )
        )
        self.audit.record("disruption", snapshot["disruption_id"], action, snapshot, now, cid)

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
        return Scope(line_ids, tuple(sorted(draft.stops)), self._match(candidate, now))

    def _match(self, candidate: Disruption, now: datetime) -> tuple[uuid.UUID, ...]:
        """The trips of a line form that the disruption covers now, by the effects function
        itself, so matching and the rebuild cannot disagree (TD-006)."""
        window = candidate.window()
        if window is None:
            return ()
        trips = self.trips.trips_between(candidate.line_ids, *window)
        stored = self.trips.stop_times_of([trip.trip_id for trip in trips])
        return tuple(sorted(
            trip.trip_id for trip in trips
            if stored.get(trip.trip_id)
            and candidate.disruption_id in effects.apply(
                trip, effects.stored_plan(stored[trip.trip_id]), stored[trip.trip_id],
                [candidate], now,
            ).causes
        ))

    # Update, resolution, withdrawal (TD-006 to TD-008) ------------------------------------------

    def _lock_open(self, disruption_id: uuid.UUID) -> Disruption:
        """The disruption FOR UPDATE, then its lines and alternative stops (TD-008); the trips are
        locked by the rebuild."""
        self.store.limit_lock_wait()
        disruption = self.store.lock(disruption_id)
        if disruption is None:
            raise DisruptionNotFound()
        if disruption.resolved_at is not None or disruption.withdrawn_at is not None:
            raise DisruptionClosed()
        self.store.line_statuses(disruption.line_ids, lock=True)
        alternatives = sorted({alt for _, alt in disruption.alternatives if alt is not None})
        if alternatives:
            self.store.stop_statuses(alternatives, lock=True)
        return disruption

    def update(
        self, disruption_id: uuid.UUID, changes: dict[str, Any], correlation_id: str
    ) -> dict[str, Any]:
        """Change description, ends_at or delay_minutes, and re-apply the disruption to its
        trips. Moving ends_at links the trips a line form now covers (TD-006); an update that
        changes nothing writes nothing (TD-007)."""
        assert self.planner is not None
        disruption = self._lock_open(disruption_id)
        if "delay_minutes" in changes and disruption.type != DELAY:
            raise InvalidScope("Only a delay has delay_minutes.")
        ends_at = changes.get("ends_at", disruption.ends_at)
        if ends_at is not None and ends_at <= disruption.starts_at:
            raise InvalidScope("ends_at must be after starts_at.")
        changed = {
            name: value for name, value in changes.items()
            if getattr(disruption, name) != value
        }
        now = self.clock()
        if not changed:
            return disruption.snapshot(derived_status(disruption, now))
        self.store.update_disruption(disruption_id, changed, now)
        if set(changed) & {"ends_at", "delay_minutes"}:
            linked = set(disruption.trip_ids)
            if "ends_at" in changed and not disruption.trips_named:
                matched = self._match(replace(disruption, ends_at=ends_at), now)
                self.store.link_trips(disruption_id, [t for t in matched if t not in linked])
                linked |= set(matched)
            self.planner.rebuild(sorted(linked), disruption_id, now, correlation_id)
        snapshot = self._snapshot(disruption_id, now)
        self._changed("updated", snapshot, now, correlation_id)
        return snapshot

    def resolve(self, disruption_id: uuid.UUID, correlation_id: str) -> dict[str, Any]:
        """resolved_at = now: the window closes now, and the disruption stays as history."""
        return self._close(disruption_id, "resolved_at", "resolved", correlation_id)

    def withdraw(self, disruption_id: uuid.UUID, correlation_id: str) -> dict[str, Any]:
        """withdrawn_at = now: the effects on trips that have not passed are reverted."""
        return self._close(disruption_id, "withdrawn_at", "withdrawn", correlation_id)

    def _close(
        self, disruption_id: uuid.UUID, field: str, action: str, correlation_id: str
    ) -> dict[str, Any]:
        assert self.planner is not None
        disruption = self._lock_open(disruption_id)
        now = self.clock()
        self.store.update_disruption(disruption_id, {field: now}, now)
        self.planner.rebuild(disruption.trip_ids, disruption_id, now, correlation_id)
        snapshot = self._snapshot(disruption_id, now)
        self._changed(action, snapshot, now, correlation_id)
        return snapshot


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
