"""In-memory stand-ins for the trip planner's store and the outbox, shared by the schedule
service tests and the trip-window task tests. SQL and locks are covered by the integration tests
against real PostgreSQL."""

import uuid
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timezone

from core.network.model import ACTIVE, ConcurrentChange, LineStop
from core.schedules.model import PUBLISHED, SCHEDULED, PlannedTrip, Schedule, TemplateTrip
from core.schedules.planner import stop_rows
from core.trips.timing import stop_times

LINE = uuid.UUID(int=1)
A, B, C, D = (uuid.UUID(int=index) for index in range(10, 14))
WEEKDAYS = (1, 2, 3, 4, 5)
# The updated_at of the schedules the fake publishes; no planner rule reads it.
PUBLISHED_AT = datetime(2026, 12, 1, tzinfo=timezone.utc)


def minutes(local_time: str) -> int:
    hours, mins = local_time.split(":")
    return int(hours) * 60 + int(mins)


class MemoryPlannerStore:
    def __init__(self, stops=((A, 0), (B, 40), (C, 75))):
        self.status = ACTIVE
        self.stops = [LineStop(*stop) for stop in stops]
        self.schedules: list[Schedule] = []
        self.trips: dict[uuid.UUID, PlannedTrip] = {}
        self.times: dict[uuid.UUID, list[dict]] = {}
        self.updated: dict[uuid.UUID, datetime] = {}
        self.disruptions: list = []
        self.links: dict[uuid.UUID, set[uuid.UUID]] = {}
        # The day ranges of trip_keys calls: projection reads stored keys only within the window.
        self.trip_key_reads: list[tuple[date, date]] = []

    def line_status(self, line_id):
        return self.status

    def line_stops(self, line_id):
        return list(self.stops)

    def published_schedules(self, line_id, first, last):
        return [
            schedule for schedule in self.schedules
            if schedule.status == PUBLISHED and schedule.valid_from <= last
            and schedule.valid_to >= first
        ]

    def lock_trips(self, line_id, first, last):
        pass

    def trips_on_days(self, line_id, first, last):
        return [trip for trip in self.trips.values() if first <= trip.service_day <= last]

    def trip_keys(self, line_id, first, last):
        self.trip_key_reads.append((first, last))
        return [
            (trip.schedule_trip_id, trip.service_day) for trip in self.trips.values()
            if first <= trip.service_day <= last
        ]

    def unstarted_trips(self, line_id, now, first):
        return [
            trip for trip in self.trips.values()
            if trip.status == SCHEDULED and trip.service_day >= first
            and trip.first_expected_at > now
        ]

    def stop_times_of(self, trip_ids):
        return {trip_id: self.times[trip_id] for trip_id in trip_ids}

    def lock_trips_by_id(self, trip_ids):
        return [self.trips[trip_id] for trip_id in sorted(set(trip_ids)) if trip_id in self.trips]

    def _store(self, trip, times, now):
        self.trips[trip.trip_id] = replace(trip, first_expected_at=times[0]["expected_at"])
        self.times[trip.trip_id] = times
        self.updated[trip.trip_id] = now

    def insert_trips(self, trips, now):
        for trip, rows in trips:
            self._store(trip, rows, now)

    def set_trip_status(self, trip_ids, status, now):
        for trip_id in trip_ids:
            self.trips[trip_id] = replace(self.trips[trip_id], status=status)
            self.updated[trip_id] = now

    def replace_stop_times(self, trips, now):
        for trip_id, rows in trips.items():
            self._store(self.trips[trip_id], rows, now)

    def covering_disruptions(self, line_id, since):
        # Coarser than the SQL (no window filter): the effects function filters exactly.
        return [
            item for item in self.disruptions
            if line_id in item.line_ids and item.withdrawn_at is None
        ]

    def link_trips(self, disruption_id, trip_ids):
        self.links.setdefault(disruption_id, set()).update(trip_ids)

    # Test helpers ------------------------------------------------------------------------------

    def publish(self, priority, valid_from, valid_to, departures=("07:15", "23:30"),
                days_of_week=WEEKDAYS) -> Schedule:
        schedule = Schedule(
            uuid.uuid4(), LINE, f"Priority {priority}", PUBLISHED, days_of_week, valid_from,
            valid_to, priority, PUBLISHED_AT,
            tuple(TemplateTrip(uuid.uuid4(), minutes(d), 80) for d in departures),
        )
        self.schedules.append(schedule)
        return schedule

    def seed(self, schedule, day, status=SCHEDULED, template=0, line_stops=None) -> uuid.UUID:
        """A trip of the template on the day, with the times of the given (or current) line."""
        template_trip = schedule.trips[template]
        times = stop_times(day, template_trip.departure_minutes, line_stops or self.stops)
        trip = PlannedTrip(
            uuid.uuid4(), LINE, schedule.schedule_id, template_trip.schedule_trip_id, day, status,
            template_trip.capacity, template_trip.departure_minutes, None,
        )
        self._store(trip, stop_rows(times), datetime(2026, 12, 1, tzinfo=timezone.utc))
        return trip.trip_id

    def on(self, day, status=None) -> dict[uuid.UUID, list[str]]:
        """Schedule id -> sorted statuses of its trips on the day."""
        found: dict = {}
        for trip in self.trips.values():
            if trip.service_day == day and status in (None, trip.status):
                found.setdefault(trip.schedule_id, []).append(trip.status)
        return {key: sorted(value) for key, value in found.items()}


class MemoryOutbox:
    def __init__(self):
        self.events: list[dict] = []

    def append(self, event):
        self.events.append(event)

    def types(self) -> list[str]:
        return [event["event_type"] for event in self.events]


class MemoryWindowStore(MemoryPlannerStore):
    """The planner's in-memory store with the task's queue and line lock. `lock_failures` line
    locks run out before one is granted, as when a staff write holds the line."""

    def __init__(self):
        super().__init__()
        self.lock_failures = 0
        self.locked_lines: list[uuid.UUID] = []

    def lock_line(self, line_id):
        if self.lock_failures:
            self.lock_failures -= 1
            raise ConcurrentChange()
        self.locked_lines.append(line_id)
        return self.status

    def lines_in_window(self, first, last):
        active = self.status == ACTIVE and self.published_schedules(LINE, first, last)
        return [LINE] if active else []

    def lines_with_published_schedules(self):
        if self.status != ACTIVE or not self.published_schedules(LINE, date.min, date.max):
            return []
        return [(LINE, max(schedule.valid_to for schedule in self.schedules))]


def memory_transaction(store, outbox):
    """A transaction over the stores: an error restores what it had changed."""

    @contextmanager
    def transaction():
        saved = deepcopy((store.trips, store.times, store.updated, store.links, outbox.events))
        try:
            yield store, outbox
        except BaseException:
            store.trips, store.times, store.updated, store.links, outbox.events = saved
            raise

    return transaction
