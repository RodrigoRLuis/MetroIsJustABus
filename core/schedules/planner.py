"""The trip planner (TD-003 to TD-005, TD-008 of add-schedules-and-trips): generates, reconciles
and recomputes the trips of one line. No HTTP and no SQL: it works on the request's connection
through its store and writes one snapshot event per changed trip through the outbox.

A trip has started once its first stop's expected_at is at or before now (TD-004); started trips
are never changed. Every stop time comes from `core.trips.timing.stop_times`, so generation,
recompute and reinstatement agree. Right after that function, `core.disruptions.effects.apply`
gives each trip the effects of the disruptions that cover it (TD-005 of add-disruption-management),
so a generated trip may be born cancelled or with stops not served, and a recompute keeps delays.

Trips are stored only within the rolling window (TD-001 to TD-003 of add-rolling-trip-generation):
staff schedule actions and the `trip-window` worker task reconcile at most its 7 days.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Protocol

from core.disruptions import effects
from core.disruptions.effects import TripState, stored_plan
from core.disruptions.model import Disruption
from core.network.model import ACTIVE, LineStop
from core.schedules.model import (
    CANCELLED,
    SCHEDULED,
    WITHDRAWN,
    PlannedTrip,
    Schedule,
    TemplateTrip,
    days,
    winning_schedule,
)
from core.trips.model import ProjectedTrip
from core.trips.service import snapshot
from core.trips.timing import StopTime, lisbon_date, lisbon_day_bounds, stop_times
from platform_common.events import event_envelope

# TD-001 of add-rolling-trip-generation: today in Lisbon and the 6 days after it. A product rule,
# the same in every environment; tests move the clock instead.
TRIP_WINDOW_DAYS = 7


# A projected trip is never stored, so no disruption names it: this id matches no named trip.
UNSTORED_TRIP_ID = uuid.UUID(int=0)


def window_end(now: datetime) -> date:
    """The last service day of the rolling window at `now`."""
    return lisbon_date(now) + timedelta(days=TRIP_WINDOW_DAYS - 1)


class PlannerStore(Protocol):
    def line_status(self, line_id: uuid.UUID) -> str: ...

    def line_stops(self, line_id: uuid.UUID) -> list[LineStop]: ...

    def published_schedules(
        self, line_id: uuid.UUID, first: date, last: date
    ) -> list[Schedule]: ...

    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None) -> None: ...

    def trips_on_days(self, line_id: uuid.UUID, first: date, last: date) -> list[PlannedTrip]: ...

    def trip_keys(
        self, line_id: uuid.UUID, first: date, last: date
    ) -> list[tuple[uuid.UUID, date]]:
        """The (schedule_trip_id, service_day) of the line's stored trips on the days, in any
        status, without locking them: what a projection needs to leave them out."""
        ...

    def unstarted_trips(
        self, line_id: uuid.UUID, now: datetime, first: date
    ) -> list[PlannedTrip]: ...

    def lock_trips_by_id(self, trip_ids: Sequence[uuid.UUID]) -> list[PlannedTrip]: ...

    def stop_times_of(
        self, trip_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[dict[str, Any]]]: ...

    def insert_trips(
        self, trips: list[tuple[PlannedTrip, list[dict[str, Any]]]], now: datetime
    ) -> None: ...

    def set_trip_status(self, trip_ids: list[uuid.UUID], status: str, now: datetime) -> None: ...

    def replace_stop_times(
        self, trips: dict[uuid.UUID, list[dict[str, Any]]], now: datetime
    ) -> None: ...

    def covering_disruptions(self, line_id: uuid.UUID, since: datetime) -> list[Disruption]:
        """The DisruptionReader of TD-005 of add-disruption-management."""
        ...

    def link_trips(self, disruption_id: uuid.UUID, trip_ids: Sequence[uuid.UUID]) -> None: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


def stop_rows(stops: Sequence[StopTime]) -> list[dict[str, Any]]:
    """Stop times as stored rows, without disruption effects."""
    return [
        {**stop._asdict(), "not_served": False, "alternative_stop_id": None} for stop in stops
    ]


# A trip to rebuild: its row, its planned stop times and its stored stop rows (None when new).
Entry = tuple[PlannedTrip, list[StopTime], list[dict[str, Any]] | None]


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
        """TD-005: the published schedule with the highest priority covering the day."""
        return winning_schedule(self.schedules, day)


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
        the line's current stops, keeping the trip row and the disruptions' effects; only trips
        whose stored rows change are written and get a core.trip.scheduled (TD-008)."""
        trips = self.store.unstarted_trips(line_id, now, lisbon_date(now))
        if not trips:
            return
        stops = self.store.line_stops(line_id)
        stored = self.store.stop_times_of([trip.trip_id for trip in trips])
        entries: list[Entry] = [
            (trip, stop_times(trip.service_day, trip.departure_minutes, stops),
             stored.get(trip.trip_id, []))
            for trip in trips
        ]
        rebuilt, disruptions = self._effects(line_id, entries, now)
        changed = [
            (trip, state) for trip, state in rebuilt
            if state.status != trip.status
            or state.stops != [effects.stored_row(row) for row in stored.get(trip.trip_id, [])]
        ]
        if not changed:
            return
        self._write(changed, stored, now)
        self._link(disruptions, changed)
        for trip, state in changed:
            self._event("core.trip.scheduled", trip, state.status, state.stops, now,
                        correlation_id)

    def rebuild(
        self,
        trip_ids: Sequence[uuid.UUID],
        cause_disruption_id: uuid.UUID,
        now: datetime,
        correlation_id: str,
    ) -> None:
        """Rebuild the trips a disruption write touched (TD-005 of add-disruption-management):
        each under every disruption that covers it now, writing only the trips whose state
        changes, each with one event naming the change and its cause (TD-007). The caller has
        locked the trips' lines; the trips are locked here, in trip_id order (TD-008).

        TD-003: a started trip keeps its stored plan. A cancelled trip that has not started and
        comes back takes the times its line gives now, as reinstatement does, unless its schedule
        no longer wins its day or its line is deactivated: then it is withdrawn instead.
        """
        locked = [
            trip for trip in self.store.lock_trips_by_id(trip_ids) if trip.status != WITHDRAWN
        ]
        stored = self.store.stop_times_of([trip.trip_id for trip in locked])
        # A trip stored without stop times is never touched (as in `started`).
        trips = [trip for trip in locked if stored.get(trip.trip_id)]
        if not trips:
            return
        by_line: dict[uuid.UUID, list[PlannedTrip]] = defaultdict(list)
        for trip in trips:
            by_line[trip.line_id].append(trip)
        for line_id in sorted(by_line):
            self._rebuild_line(line_id, by_line[line_id], stored, cause_disruption_id, now,
                               correlation_id)

    def _rebuild_line(
        self,
        line_id: uuid.UUID,
        trips: list[PlannedTrip],
        stored: dict[uuid.UUID, list[dict[str, Any]]],
        cause: uuid.UUID,
        now: datetime,
        cid: str,
    ) -> None:
        entries: list[Entry] = [
            (trip, stored_plan(stored[trip.trip_id]), stored[trip.trip_id]) for trip in trips
        ]
        rebuilt, disruptions = self._effects(line_id, entries, now)
        lifted = [
            trip for trip, state in rebuilt
            if trip.status == CANCELLED and state.status == SCHEDULED and not started(trip, now)
        ]
        withdraw: list[PlannedTrip] = []
        if lifted:
            context = self._line_days(
                line_id, min(t.service_day for t in lifted), max(t.service_day for t in lifted)
            )
            fresh: list[Entry] = []
            for trip in lifted:
                winner = context.winner(trip.service_day)
                if context.active and winner and winner.schedule_id == trip.schedule_id:
                    times = stop_times(trip.service_day, trip.departure_minutes, context.stops)
                    fresh.append((trip, times, None))
                else:
                    withdraw.append(trip)
            recomputed, _ = self._effects(line_id, fresh, now)
            replaced = {trip.trip_id: state for trip, state in recomputed}
            rebuilt = [
                (trip, replaced.get(trip.trip_id, state)) for trip, state in rebuilt
                if trip not in withdraw
            ]
        changed = [
            (trip, state) for trip, state in rebuilt
            if state.status != trip.status
            or state.stops != [effects.stored_row(row) for row in stored[trip.trip_id]]
        ]
        if withdraw:
            self.store.set_trip_status([trip.trip_id for trip in withdraw], WITHDRAWN, now)
            for trip in withdraw:
                self._event("core.trip.withdrawn", trip, WITHDRAWN, stored[trip.trip_id], now,
                            cid, cause)
        if not changed:
            return
        self._write(changed, stored, now)
        self._link(disruptions, changed)
        for trip, state in changed:
            event_type = change_event(trip.status, stored[trip.trip_id], state)
            self._event(event_type, trip, state.status, state.stops, now, cid, cause)

    def window_end(self, now: datetime) -> date:
        """The TripProjection of core/trips: where stored trips end and projected ones begin."""
        return window_end(now)

    def project(
        self, line_id: uuid.UUID, first: date, last: date, now: datetime
    ) -> Iterator[tuple[date, list[ProjectedTrip]]]:
        """TD-004 of add-rolling-trip-generation: the trips the window has not stored yet on each
        day of the range from today, as generation will create them (`unstored`: the day's
        winner's template trips with no stored trip and a first stop after now; `stop_times` on
        the line's current stops; `effects.apply` for a new trip), writing nothing. Within the
        window these are the trips of a day the `trip-window` task has not reached yet; after it,
        where nothing is stored (TD-003), every template trip of the winner. The line's data is
        read once, on the first day asked for, stored trips' keys only for the days within the
        window; the days are computed one at a time, so a caller that stops early pays less.
        Yields each day that has trips, in order."""
        first = max(first, lisbon_date(now))
        if first > last or self.store.line_status(line_id) != ACTIVE:
            return
        stops = self.store.line_stops(line_id)
        schedules = self.store.published_schedules(line_id, first, last)
        stored: dict[date, set[uuid.UUID]] = defaultdict(set)
        last_stored = min(last, window_end(now))
        if first <= last_stored:
            for schedule_trip_id, day in self.store.trip_keys(line_id, first, last_stored):
                stored[day].add(schedule_trip_id)
        # A disruption that names trips cannot name an unstored one (TD-004).
        disruptions = [
            disruption
            for disruption in self.store.covering_disruptions(line_id, lisbon_day_bounds(first)[0])
            if not disruption.trips_named and disruption.window() is not None
        ]
        for day in days(first, last):
            winner = winning_schedule(schedules, day)
            if winner is None:
                continue
            projected = []
            for template, times in unstored(winner, day, stored[day], stops, now):
                trip = PlannedTrip(
                    UNSTORED_TRIP_ID, line_id, winner.schedule_id, template.schedule_trip_id, day,
                    SCHEDULED, template.capacity, template.departure_minutes, times[0].expected_at,
                )
                state = effects.apply(trip, times, None, spanning(disruptions, times), now)
                projected.append(ProjectedTrip(
                    line_id, winner.schedule_id, template.schedule_trip_id, day, state.status,
                    template.capacity, state.stops,
                ))
            if projected:
                yield day, projected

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
        """New trips for the template trips `unstored` gives."""
        existing = {trip.schedule_trip_id for trip in context.trips[day]}
        return [
            (new_trip(winner, template, day, times), times)
            for template, times in unstored(winner, day, existing, context.stops, now)
        ]

    def _insert(
        self, trips: list[tuple[PlannedTrip, list[StopTime]]], now: datetime, cid: str
    ) -> None:
        if not trips:
            return
        rebuilt, disruptions = self._effects(
            trips[0][0].line_id, [(trip, times, None) for trip, times in trips], now
        )
        born = [(replace(trip, status=state.status), state) for trip, state in rebuilt]
        self.store.insert_trips([(trip, state.stops) for trip, state in born], now)
        self._link(disruptions, born)
        for trip, state in born:
            self._event("core.trip.scheduled", trip, state.status, state.stops, now, cid)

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
        """Back to the times the line gives now, with the effects of the disruptions that cover
        the trip: a trip reinstated inside a cancellation comes back cancelled."""
        if not trips:
            return
        rebuilt, disruptions = self._effects(
            trips[0][0].line_id, [(trip, times, None) for trip, times in trips], now
        )
        self._set_status(rebuilt, now)
        self.store.replace_stop_times({trip.trip_id: state.stops for trip, state in rebuilt}, now)
        self._link(disruptions, rebuilt)
        for trip, state in rebuilt:
            self._event("core.trip.reinstated", trip, state.status, state.stops, now, cid)

    # Disruption effects (TD-005, TD-006 of add-disruption-management) --------------------------

    def _effects(
        self, line_id: uuid.UUID, entries: list[Entry], now: datetime
    ) -> tuple[list[tuple[PlannedTrip, TripState]], list[Disruption]]:
        """Each trip under every disruption that may cover it, read once for the line from the
        earliest first stop on."""
        if not entries:
            return [], []
        since = min(planned[0].scheduled_at for _, planned, _ in entries)
        disruptions = self.store.covering_disruptions(line_id, since)
        rebuilt = [
            (trip, effects.apply(trip, planned, stored, disruptions, now))
            for trip, planned, stored in entries
        ]
        return rebuilt, disruptions

    def _link(
        self, disruptions: list[Disruption], rebuilt: Sequence[tuple[PlannedTrip, TripState]]
    ) -> None:
        """TD-006: a disruption that matches trips (not one that names them) gains each trip it
        newly covers. Called after the trips are written, for the foreign key."""
        matching = {d.disruption_id for d in disruptions if not d.trips_named}
        covered: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        for trip, state in rebuilt:
            for disruption_id in state.causes & matching:
                covered[disruption_id].append(trip.trip_id)
        for disruption_id in sorted(covered):
            self.store.link_trips(disruption_id, covered[disruption_id])

    def _write(
        self,
        changed: Sequence[tuple[PlannedTrip, TripState]],
        stored: dict[uuid.UUID, list[dict[str, Any]]],
        now: datetime,
    ) -> None:
        """Stop times are rewritten only for trips whose stops differ from the stored rows: a
        cancellation changes the status alone (TD-004), and rewriting the stops of every trip a
        long one covers outruns core's statement timeout."""
        self._set_status(changed, now)
        restopped = {
            trip.trip_id: state.stops for trip, state in changed
            if state.stops != [effects.stored_row(row) for row in stored.get(trip.trip_id, [])]
        }
        if restopped:
            self.store.replace_stop_times(restopped, now)

    def _set_status(
        self, rebuilt: Sequence[tuple[PlannedTrip, TripState]], now: datetime
    ) -> None:
        by_status: dict[str, list[uuid.UUID]] = defaultdict(list)
        for trip, state in rebuilt:
            if state.status != trip.status:
                by_status[state.status].append(trip.trip_id)
        for status in sorted(by_status):
            self.store.set_trip_status(by_status[status], status, now)

    def _event(
        self,
        event_type: str,
        trip: PlannedTrip,
        status: str,
        stops: list[dict[str, Any]],
        now: datetime,
        correlation_id: str,
        cause_disruption_id: uuid.UUID | None = None,
    ) -> None:
        # The snapshot after the change; occurred_at equals its updated_at (TD-008). Events of a
        # disruption write name it (TD-007 of add-disruption-management).
        row = {
            "id": trip.trip_id,
            "line_id": trip.line_id,
            "schedule_id": trip.schedule_id,
            "service_day": trip.service_day,
            "status": status,
            "capacity": trip.capacity,
            "updated_at": now,
        }
        data = snapshot(row, stops)
        if cause_disruption_id is not None:
            data["cause_disruption_id"] = str(cause_disruption_id)
        self.outbox.append(
            event_envelope(event_type, data, correlation_id, "core", occurred_at=now)
        )


def unstored(
    winner: Schedule,
    day: date,
    stored: set[uuid.UUID],
    stops: Sequence[LineStop],
    now: datetime,
) -> list[tuple[TemplateTrip, list[StopTime]]]:
    """The winner's template trips that have no trip on the day yet, in any status, and whose
    first stop is after now, with their stop times: what generation creates and what projection
    lists (TD-004 of add-rolling-trip-generation), so the two cannot disagree."""
    result = []
    for template in winner.trips:
        if template.schedule_trip_id in stored:
            continue
        times = stop_times(day, template.departure_minutes, stops)
        if times[0].scheduled_at > now:
            result.append((template, times))
    return result


def spanning(disruptions: list[Disruption], times: list[StopTime]) -> list[Disruption]:
    """The disruptions whose window holds one of the trip's stop times: every effect of a
    disruption that does not name trips needs a stop time inside its window, so the others change
    nothing. Narrowing them first keeps a page of projected trips within its budget (TD-008 of
    add-rolling-trip-generation)."""
    first, last = times[0].scheduled_at, times[-1].scheduled_at
    result = []
    for disruption in disruptions:
        window = disruption.window()
        assert window is not None
        start, end = window
        if start <= last and (end is None or end > first):
            result.append(disruption)
    return result


def change_event(
    status: str, stored: Sequence[dict[str, Any]], state: TripState
) -> str:
    """TD-007 of add-disruption-management: the event naming the change, in this order. Removing
    a delay or a diversion gives the same type as applying it."""
    if status == SCHEDULED and state.status == CANCELLED:
        return "core.trip.cancelled"
    if status == CANCELLED and state.status == SCHEDULED:
        return "core.trip.reinstated"
    if [row["expected_at"] for row in stored] != [stop["expected_at"] for stop in state.stops]:
        return "core.trip.delayed"
    return "core.trip.diverted"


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
