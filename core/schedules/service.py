"""Schedule rules (FR-NET-03, FR-NET-04, FR-NET-05, FR-OCC-01; TD-001, TD-005 to TD-007 of
add-schedules-and-trips): no HTTP, no SQL.

The lifecycle is draft -> published -> withdrawn (TD-006). Publication and withdrawal lock the line
before the schedule (TD-007), write one schedule event and hand the days to the trip planner, which
writes the trip events. Repeated requests write nothing; discarded drafts write no event. Each
command that changes a schedule also writes one audit entry (TD-002 of add-history-and-audit).
Both reconcile only the days of the rolling window; later days are reconciled by the `trip-window`
worker task as they enter it (TD-003 of add-rolling-trip-generation).
"""

import uuid
from datetime import date, datetime
from typing import Any, Protocol

from core.audit.log import AuditRecorder
from core.network.model import ACTIVE, LineNotActive, LineNotFound, LineStop
from core.schedules.model import (
    DRAFT,
    PUBLISHED,
    WITHDRAWN,
    InvalidSchedule,
    Schedule,
    ScheduleNotFound,
    ScheduleStateInvalid,
    winning_schedule,
)
from core.schedules.planner import window_end
from core.trips.service import local_time
from core.trips.timing import lisbon_date, stop_times
from platform_common.auth import Clock
from platform_common.events import event_envelope

# The window holds at most 366 service days, an annual timetable in a leap year (TD-009 of
# add-rolling-trip-generation). Publication generates only the rolling window, so the length costs
# nothing; the limit still rejects a mistyped year (FR-NET-05). Migration 013 holds the same rule.
MAX_WINDOW_DAYS = 366
# The Schedule summary dropped the required `outdated`, a breaking change to the v1 event schemas,
# so both schedule events are written as version 2 (TD-012).
SCHEDULE_EVENT_VERSION = 2


class ScheduleStore(Protocol):
    def find_line_status(self, line_id: uuid.UUID) -> str | None: ...

    def lock_line(self, line_id: uuid.UUID) -> str | None: ...

    def line_stops(self, line_id: uuid.UUID) -> list[LineStop]: ...

    def insert_schedule(
        self,
        line_id: uuid.UUID,
        name: str,
        days_of_week: list[int],
        valid_from: date,
        valid_to: date,
        priority: int,
        trips: list[tuple[int, int]],
        now: datetime,
    ) -> Schedule: ...

    def find_schedule(self, schedule_id: uuid.UUID) -> Schedule | None: ...

    def lock_schedule(self, schedule_id: uuid.UUID) -> Schedule | None: ...

    def list_schedules(self, line_id: uuid.UUID | None) -> list[Schedule]: ...

    def set_status(self, schedule_id: uuid.UUID, status: str, now: datetime) -> Schedule: ...

    def published_schedules(
        self, line_id: uuid.UUID, first: date, last: date
    ) -> list[Schedule]: ...


class TripReconcile(Protocol):
    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None = None) -> None: ...

    def reconcile(
        self, line_id: uuid.UUID, first: date, last: date, now: datetime, correlation_id: str
    ) -> None: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


class NoticeReader(Protocol):
    """The disruption service of core/disruptions, as the timetable needs it (TD-004 of
    add-passenger-consultation)."""

    def notices(self, line_id: uuid.UUID, day: date) -> list[dict[str, Any]]: ...


def template_trips(
    schedule: Schedule, line_stops: list[LineStop], day: date
) -> list[dict[str, Any]]:
    """TemplateTrip of core-v1.yaml, ordered by departure: stop times are computed from the line's
    current stops and travel times (TD-001), never stored. Local times are wall-clock minutes after
    the service day's midnight, so they are the same on any day, a daylight-saving day included;
    only the instants, which are not returned, depend on it (TD-003 of add-passenger-consultation).
    """
    return [
        {
            "schedule_trip_id": str(trip.schedule_trip_id),
            "departure": local_time(trip.departure_minutes),
            "capacity": trip.capacity,
            "stop_times": [
                {
                    "sequence": stop.sequence,
                    "stop_id": str(stop.stop_id),
                    "local_time": local_time(stop.local_minutes),
                }
                for stop in stop_times(day, trip.departure_minutes, line_stops)
            ],
        }
        for trip in schedule.trips
    ]


def detail(schedule: Schedule, line_stops: list[LineStop]) -> dict[str, Any]:
    """ScheduleDetail of core-v1.yaml."""
    trips = template_trips(schedule, line_stops, schedule.valid_from)
    return {**schedule.summary(), "trips": trips}


class ScheduleService:
    def __init__(
        self,
        store: ScheduleStore,
        planner: TripReconcile,
        clock: Clock,
        outbox: EventOutbox,
        notices: NoticeReader | None = None,
        audit: AuditRecorder | None = None,
    ):
        # Only the timetable reads notices; only the writes need an audit (TD-005 of
        # add-history-and-audit).
        self.store = store
        self.planner = planner
        self.clock = clock
        self.outbox = outbox
        self.notices = notices
        self.audit = audit

    def create(
        self,
        line_id: uuid.UUID,
        name: str,
        days_of_week: list[int],
        valid_from: date,
        valid_to: date,
        priority: int,
        trips: list[tuple[int, int]],
        correlation_id: str,
    ) -> dict[str, Any]:
        """A draft and its template trips ((departure_minutes, capacity)), with no trip and no
        event: nothing exists for passengers until publication (TD-006). It is still a staff
        change, so it has its audit entry."""
        if valid_to < valid_from:
            raise InvalidSchedule("valid_to must not be before valid_from.")
        if (valid_to - valid_from).days >= MAX_WINDOW_DAYS:
            raise InvalidSchedule(f"The window spans at most {MAX_WINDOW_DAYS} service days.")
        status = self.store.find_line_status(line_id)
        if status is None:
            raise LineNotFound()
        if status != ACTIVE:
            raise LineNotActive()
        now = self.clock()
        schedule = self.store.insert_schedule(
            line_id, name, days_of_week, valid_from, valid_to, priority, trips, now
        )
        created = detail(schedule, self.store.line_stops(line_id))
        self._record(schedule, "created", created, now, correlation_id)
        return created

    def get(self, schedule_id: uuid.UUID) -> dict[str, Any]:
        schedule = self.store.find_schedule(schedule_id)
        if schedule is None:
            raise ScheduleNotFound()
        return detail(schedule, self.store.line_stops(schedule.line_id))

    def list_schedules(self, line_id: uuid.UUID | None) -> list[Schedule]:
        return self.store.list_schedules(line_id)

    def timetable(self, line_id: uuid.UUID, day: date) -> dict[str, Any]:
        """Timetable of core-v1.yaml: what is planned (TD-007 of add-core-schema-and-contracts).
        The day's winning schedule's template trips on the line's current stops, and the notices.
        A deactivated line runs nothing, so its timetable is empty (TD-002, TD-003 of
        add-passenger-consultation)."""
        assert self.notices is not None
        status = self.store.find_line_status(line_id)
        if status is None:
            raise LineNotFound()
        result: dict[str, Any] = {
            "line_id": str(line_id), "date": day.isoformat(), "schedule_id": None, "trips": [],
            "notices": [],
        }
        if status != ACTIVE:
            return result
        winner = winning_schedule(self.store.published_schedules(line_id, day, day), day)
        if winner is not None:
            result["schedule_id"] = str(winner.schedule_id)
            result["trips"] = template_trips(winner, self.store.line_stops(line_id), day)
        result["notices"] = self.notices.notices(line_id, day)
        return result

    def _lock(self, schedule_id: uuid.UUID) -> tuple[str, Schedule]:
        """Line first, then schedule (TD-007). The line id is read before the lock; it never
        changes."""
        found = self.store.find_schedule(schedule_id)
        if found is None:
            raise ScheduleNotFound()
        line_status = self.store.lock_line(found.line_id)
        schedule = self.store.lock_schedule(schedule_id)
        assert line_status is not None and schedule is not None
        return line_status, schedule

    def publish(self, schedule_id: uuid.UUID, correlation_id: str) -> Schedule:
        line_status, schedule = self._lock(schedule_id)
        # The lifecycle table before the checks of a draft, so a retry after the line was
        # deactivated still answers 200 (TD-006).
        if schedule.status == PUBLISHED:
            return schedule
        if schedule.status == WITHDRAWN:
            raise ScheduleStateInvalid("A withdrawn schedule cannot be published.")
        if line_status != ACTIVE:
            raise LineNotActive()
        now, last = self._lock_trips(schedule)
        # A window that started in the past generates from today; one that ended cannot.
        if schedule.valid_to < lisbon_date(now):
            raise InvalidSchedule("The schedule's window lies entirely in the past.")
        published = self.store.set_status(schedule_id, PUBLISHED, now)
        self._event("core.schedule.published", published, now, correlation_id)
        self._record(published, "published", published.summary(), now, correlation_id)
        self.planner.reconcile(published.line_id, published.valid_from, last, now, correlation_id)
        return published

    def withdraw(self, schedule_id: uuid.UUID, correlation_id: str) -> Schedule:
        _, schedule = self._lock(schedule_id)
        if schedule.status == WITHDRAWN:
            return schedule
        if schedule.status == DRAFT:
            # A draft has no trips, so its withdrawal reconciles nothing and locks none.
            now, last = self.clock(), schedule.valid_to
        else:
            now, last = self._lock_trips(schedule)
        withdrawn = self.store.set_status(schedule_id, WITHDRAWN, now)
        self._record(withdrawn, "withdrawn", withdrawn.summary(), now, correlation_id)
        if schedule.status == DRAFT:
            # Discarded: no passenger ever saw the draft, so there is nothing to tell (TD-006).
            return withdrawn
        self._event("core.schedule.withdrawn", withdrawn, now, correlation_id)
        self.planner.reconcile(withdrawn.line_id, withdrawn.valid_from, last, now, correlation_id)
        return withdrawn

    def _record(
        self, schedule: Schedule, action: str, snapshot: dict[str, Any], now: datetime, cid: str
    ) -> None:
        assert self.audit is not None
        self.audit.record("schedule", schedule.schedule_id, action, snapshot, now, cid)

    def _lock_trips(self, schedule: Schedule) -> tuple[datetime, date]:
        """Lock the trips reconcile may change, then read now (TD-007). Returns now and the last
        day to reconcile: valid_to, or the window's end if earlier (TD-003 of
        add-rolling-trip-generation). Both days come from the reading before the lock, which is
        never later than now's, so every trip reconcile reads is locked; a window day that a
        midnight passed in between adds is left to the worker's next run."""
        before = self.clock()
        first = max(schedule.valid_from, lisbon_date(before))
        last = min(schedule.valid_to, window_end(before))
        self.planner.lock_trips(schedule.line_id, first, last)
        return self.clock(), last

    def _event(self, event_type: str, schedule: Schedule, now: datetime, cid: str) -> None:
        self.outbox.append(
            event_envelope(
                event_type,
                schedule.summary(),
                cid,
                "core",
                occurred_at=now,
                event_version=SCHEDULE_EVENT_VERSION,
            )
        )
