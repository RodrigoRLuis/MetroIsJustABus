"""The trip planner (TD-003 to TD-005, TD-008 of add-schedules-and-trips): generates, reconciles
and recomputes the trips of one line. No HTTP and no SQL: it works on the request's connection
through its store and writes one snapshot event per changed trip through the outbox.

A trip has started once its first stop's expected_at is at or before now (TD-004); started trips
are never changed. Every stop time comes from `core.trips.timing.stop_times`, so generation,
recompute and reinstatement agree. FEAT-CORE-06 applies disruption effects right after that
function.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol

from core.network.model import ACTIVE, LineStop
from core.schedules.model import (
    SCHEDULED,
    WITHDRAWN,
    PlannedTrip,
    Schedule,
    TemplateTrip,
    days,
)
from core.trips.service import snapshot
from core.trips.timing import StopTime, lisbon_date, stop_times
from platform_common.events import event_envelope


class PlannerStore(Protocol):
    def line_status(self, line_id: uuid.UUID) -> str: ...

    def line_stops(self, line_id: uuid.UUID) -> list[LineStop]: ...

    def published_schedules(
        self, line_id: uuid.UUID, first: date, last: date
    ) -> list[Schedule]: ...

    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None) -> None: ...

    def trips_on_days(self, line_id: uuid.UUID, first: date, last: date) -> list[PlannedTrip]: ...

    def unstarted_trips(
        self, line_id: uuid.UUID, now: datetime, first: date
    ) -> list[PlannedTrip]: ...

    def stop_times_of(
        self, trip_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[dict[str, Any]]]: ...

    def insert_trips(
        self, trips: list[tuple[PlannedTrip, list[StopTime]]], now: datetime
    ) -> None: ...

    def set_trip_status(self, trip_ids: list[uuid.UUID], status: str, now: datetime) -> None: ...

    def replace_stop_times(
        self, trips: dict[uuid.UUID, list[StopTime]], now: datetime
    ) -> None: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


def stop_rows(stops: Sequence[StopTime]) -> list[dict[str, Any]]:
    """Stop times as stored rows: no disruption effects yet."""
    return [
        {**stop._asdict(), "not_served": False, "alternative_stop_id": None} for stop in stops
    ]


def planned_times(rows: Sequence[dict[str, Any]]) -> list[tuple]:
    """What a recompute may change: sequence, stop, local time and scheduled instant. A delay or
    diversion alone is not a change of the plan."""
    return [
        (row["sequence"], row["stop_id"], row["local_minutes"], row["scheduled_at"])
        for row in rows
    ]


def started(trip: PlannedTrip, now: datetime) -> bool:
    # A trip stored without stop times is never touched.
    return trip.first_expected_at is None or trip.first_expected_at <= now


@dataclass(frozen=True)
class LineDays:
    """What reconciliation needs to know about a line on a range of days, read once."""

    active: bool
    stops: list[LineStop]
    schedules: list[Schedule]
    trips: dict[date, list[PlannedTrip]]

    def winner(self, day: date) -> Schedule | None:
        """TD-005: the published schedule with the highest priority covering the day; the
        exclusion constraint leaves at most one per priority."""
        covering = [schedule for schedule in self.schedules if schedule.covers(day)]
        return max(covering, key=lambda schedule: schedule.priority, default=None)


class TripPlanner:
    def __init__(self, store: PlannerStore, outbox: EventOutbox):
        self.store = store
        self.outbox = outbox

    # Operations --------------------------------------------------------------------------------

    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None = None) -> None:
        """TD-007: lock the line's trips from `first` before the request reads its now. A capacity
        override waiting for one of them then reads the row this request commits, and a request
        waiting for one reads a later now than the one that held it, so each trip's newest event
        carries the row core holds."""
        self.store.lock_trips(line_id, first, last)

    def generate(
        self, schedule: Schedule, first: date, last: date, now: datetime, correlation_id: str
    ) -> None:
        """Create the missing trips of the schedule on the days of the range it wins. Never for
        days before today in Lisbon nor for runs whose first stop is at or before now (TD-004)."""
        first = max(first, lisbon_date(now))
        if first > last:
            return
        context = self._line_days(schedule.line_id, first, last)
        if not context.active:
            return
        new = []
        for day in days(first, last):
            winner = context.winner(day)
            if winner is not None and winner.schedule_id == schedule.schedule_id:
                new.extend(self._missing(context, winner, day, now))
        self._insert(new, now, correlation_id)

    def reconcile(
        self, line_id: uuid.UUID, first: date, last: date, now: datetime, correlation_id: str
    ) -> None:
        """TD-005 on each day of the range from today: withdraw the unstarted trips of schedules
        that do not win the day, reinstate the winner's withdrawn ones and generate its missing
        ones. Cancelled and started trips are left alone; a deactivated line only withdraws."""
        first = max(first, lisbon_date(now))
        if first > last:
            return
        context = self._line_days(line_id, first, last)
        withdraw: list[PlannedTrip] = []
        reinstate: list[tuple[PlannedTrip, list[StopTime]]] = []
        new: list[tuple[PlannedTrip, list[StopTime]]] = []
        for day in days(first, last):
            winner = context.winner(day)
            winner_id = winner.schedule_id if winner else None
            for trip in context.trips[day]:
                if trip.status == SCHEDULED and trip.schedule_id != winner_id:
                    if not started(trip, now):
                        withdraw.append(trip)
                elif trip.status == WITHDRAWN and trip.schedule_id == winner_id and context.active:
                    # A withdrawn trip's stored times may be stale: it is judged, and
                    # reinstated, with the times the line gives now (TD-004).
                    times = stop_times(day, trip.departure_minutes, context.stops)
                    if times[0].scheduled_at > now:
                        reinstate.append((trip, times))
            if winner is not None and context.active:
                new.extend(self._missing(context, winner, day, now))
        self._withdraw(withdraw, now, correlation_id)
        self._reinstate(reinstate, now, correlation_id)
        self._insert(new, now, correlation_id)

    def recompute_line(self, line_id: uuid.UUID, now: datetime, correlation_id: str) -> None:
        """TD-003: recompute every scheduled, unstarted trip of the line from its departure and
        the line's current stops, keeping the trip row; only trips whose times change are
        written and get a core.trip.scheduled (TD-008)."""
        trips = self.store.unstarted_trips(line_id, now, lisbon_date(now))
        if not trips:
            return
        stops = self.store.line_stops(line_id)
        stored = self.store.stop_times_of([trip.trip_id for trip in trips])
        changed = []
        for trip in trips:
            times = stop_times(trip.service_day, trip.departure_minutes, stops)
            if planned_times(stop_rows(times)) != planned_times(stored.get(trip.trip_id, [])):
                changed.append((trip, times))
        if not changed:
            return
        self.store.replace_stop_times({trip.trip_id: times for trip, times in changed}, now)
        for trip, times in changed:
            self._event("core.trip.scheduled", trip, SCHEDULED, stop_rows(times), now,
                        correlation_id)

    # Steps -------------------------------------------------------------------------------------

    def _line_days(self, line_id: uuid.UUID, first: date, last: date) -> LineDays:
        trips: dict[date, list[PlannedTrip]] = defaultdict(list)
        for trip in self.store.trips_on_days(line_id, first, last):
            trips[trip.service_day].append(trip)
        return LineDays(
            active=self.store.line_status(line_id) == ACTIVE,
            stops=self.store.line_stops(line_id),
            schedules=self.store.published_schedules(line_id, first, last),
            trips=trips,
        )

    def _missing(
        self, context: LineDays, winner: Schedule, day: date, now: datetime
    ) -> list[tuple[PlannedTrip, list[StopTime]]]:
        """New trips for the winner's template trips that have no trip on the day yet, in any
        status, and whose first stop is after now."""
        existing = {trip.schedule_trip_id for trip in context.trips[day]}
        result = []
        for template in winner.trips:
            if template.schedule_trip_id in existing:
                continue
            times = stop_times(day, template.departure_minutes, context.stops)
            if times[0].scheduled_at > now:
                result.append((new_trip(winner, template, day, times), times))
        return result

    def _insert(
        self, trips: list[tuple[PlannedTrip, list[StopTime]]], now: datetime, cid: str
    ) -> None:
        if not trips:
            return
        self.store.insert_trips(trips, now)
        for trip, times in trips:
            self._event("core.trip.scheduled", trip, SCHEDULED, stop_rows(times), now, cid)

    def _withdraw(self, trips: list[PlannedTrip], now: datetime, cid: str) -> None:
        if not trips:
            return
        ids = [trip.trip_id for trip in trips]
        self.store.set_trip_status(ids, WITHDRAWN, now)
        stored = self.store.stop_times_of(ids)
        for trip in trips:
            self._event("core.trip.withdrawn", trip, WITHDRAWN, stored.get(trip.trip_id, []), now,
                        cid)

    def _reinstate(
        self, trips: list[tuple[PlannedTrip, list[StopTime]]], now: datetime, cid: str
    ) -> None:
        if not trips:
            return
        self.store.set_trip_status([trip.trip_id for trip, _ in trips], SCHEDULED, now)
        self.store.replace_stop_times({trip.trip_id: times for trip, times in trips}, now)
        for trip, times in trips:
            self._event("core.trip.reinstated", trip, SCHEDULED, stop_rows(times), now, cid)

    def _event(
        self,
        event_type: str,
        trip: PlannedTrip,
        status: str,
        stops: list[dict[str, Any]],
        now: datetime,
        correlation_id: str,
    ) -> None:
        # The snapshot after the change; occurred_at equals its updated_at (TD-008).
        row = {
            "id": trip.trip_id,
            "line_id": trip.line_id,
            "schedule_id": trip.schedule_id,
            "service_day": trip.service_day,
            "status": status,
            "capacity": trip.capacity,
            "updated_at": now,
        }
        self.outbox.append(
            event_envelope(event_type, snapshot(row, stops), correlation_id, "core",
                           occurred_at=now)
        )


def new_trip(
    schedule: Schedule, template: TemplateTrip, day: date, times: list[StopTime]
) -> PlannedTrip:
    return PlannedTrip(
        trip_id=uuid.uuid4(),
        line_id=schedule.line_id,
        schedule_id=schedule.schedule_id,
        schedule_trip_id=template.schedule_trip_id,
        service_day=day,
        status=SCHEDULED,
        capacity=template.capacity,
        departure_minutes=template.departure_minutes,
        first_expected_at=times[0].expected_at,
    )
