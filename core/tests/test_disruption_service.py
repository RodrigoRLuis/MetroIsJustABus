"""Scope validation and matching of disruption registration and preview (FR-DIS-01, FR-DIS-03 to
FR-DIS-05; TD-006 of add-disruption-management), with in-memory stores. Locks, SQL and the HTTP
codes are covered by core/tests/integration/test_disruption_endpoints.py."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from core.disruptions.model import DisruptionInput, InvalidScope, WindowInvalid
from core.disruptions.service import DisruptionWriter
from core.schedules.model import PlannedTrip
from core.schedules.planner import stop_rows
from core.trips.timing import StopTime
from testsupport.clock import FixedClock

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
LINE_3, LINE_15E, RETIRED = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
SANTOS, CAIS, RATO, CLOSED = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-07T{clock}:00+00:00")


class Network:
    def __init__(self):
        self.lines = {LINE_3: "active", LINE_15E: "active", RETIRED: "deactivated"}
        self.stops = {SANTOS: "active", CAIS: "active", RATO: "active", CLOSED: "deactivated"}
        self.served = {LINE_3: {SANTOS, RATO}, LINE_15E: {SANTOS}}
        self.locked: list[str] = []

    def line_statuses(self, line_ids, lock):
        self.locked += ["lines"] if lock else []
        return {line_id: self.lines[line_id] for line_id in line_ids if line_id in self.lines}

    def stop_statuses(self, stop_ids, lock):
        self.locked += ["stops"] if lock else []
        return {stop_id: self.stops[stop_id] for stop_id in stop_ids if stop_id in self.stops}

    def served_stops(self, line_ids):
        return {line_id: self.served.get(line_id, set()) for line_id in line_ids}


class Trips:
    def __init__(self):
        self.trips: dict[uuid.UUID, PlannedTrip] = {}
        self.times: dict[uuid.UUID, list[dict]] = {}

    def add(self, departure: str, line_id=LINE_3, status="scheduled", stops=(SANTOS, RATO),
            minutes_between=30) -> uuid.UUID:
        first = at(departure)
        times = [
            StopTime(index + 1, stop_id, 0, first + timedelta(minutes=minutes_between * index),
                     first + timedelta(minutes=minutes_between * index))
            for index, stop_id in enumerate(stops)
        ]
        trip = PlannedTrip(uuid.uuid4(), line_id, uuid.uuid4(), uuid.uuid4(), date(2026, 12, 7),
                           status, 80, 0, times[0].expected_at)
        self.trips[trip.trip_id] = trip
        self.times[trip.trip_id] = stop_rows(times)
        return trip.trip_id

    def find_trips(self, trip_ids):
        return [self.trips[trip_id] for trip_id in sorted(set(trip_ids)) if trip_id in self.trips]

    def trips_between(self, line_ids, start, end):
        return [
            trip for trip in self.trips.values()
            if trip.line_id in line_ids and trip.status != "withdrawn"
            and any(start <= row["scheduled_at"] and (end is None or row["scheduled_at"] < end)
                    for row in self.times[trip.trip_id])
        ]

    def stop_times_of(self, trip_ids):
        return {trip_id: self.times[trip_id] for trip_id in trip_ids if trip_id in self.times}


@pytest.fixture
def network():
    return Network()


@pytest.fixture
def trips():
    return Trips()


@pytest.fixture
def writer(network, trips):
    return DisruptionWriter(network, trips, FixedClock(NOW))


def draft(type, starts_at="12:00", ends_at=None, **fields) -> DisruptionInput:
    return DisruptionInput(
        type=type, description="Road works", starts_at=at(starts_at),
        ends_at=at(ends_at) if ends_at else None, **fields,
    )


def rejected(writer, body) -> None:
    with pytest.raises(InvalidScope):
        writer.scope(body, NOW)


def test_fr_dis_01_delay_names_one_trip(writer, trips):
    first, second = trips.add("13:00"), trips.add("14:00")
    delay = {"delay_minutes": 10, "delay_from_sequence": 1}

    rejected(writer, draft("delay", trip_ids=(first, second), **delay))
    rejected(writer, draft("delay", trip_ids=(first,), line_ids=(LINE_3,), **delay))
    rejected(writer, draft("delay", trip_ids=(first,), delay_minutes=10))
    rejected(writer, draft("delay", trip_ids=(uuid.uuid4(),), **delay))
    scope = writer.scope(draft("delay", trip_ids=(first,), **delay), NOW)
    assert (scope.line_ids, scope.stops, scope.trip_ids) == ((LINE_3,), (), (first,))


def test_fr_dis_01_delay_sequence_within_trip(writer, trips):
    trip_id = trips.add("13:00", stops=(SANTOS, RATO, CAIS, SANTOS))

    rejected(writer, draft("delay", trip_ids=(trip_id,), delay_minutes=10, delay_from_sequence=5))
    assert writer.scope(
        draft("delay", trip_ids=(trip_id,), delay_minutes=10, delay_from_sequence=4), NOW
    ).trip_ids == (trip_id,)


def test_fr_dis_01_cancellation_lines_or_trips_not_both(writer, trips):
    trip_id = trips.add("13:00")

    rejected(writer, draft("cancellation", line_ids=(LINE_3,), trip_ids=(trip_id,)))
    rejected(writer, draft("cancellation"))
    rejected(writer, draft("cancellation", line_ids=(LINE_3,), stops=((SANTOS, None),)))
    rejected(writer, draft("cancellation", line_ids=(LINE_3,), delay_minutes=5))
    assert writer.scope(draft("cancellation", trip_ids=(trip_id,)), NOW).trip_ids == (trip_id,)
    assert writer.scope(draft("cancellation", line_ids=(LINE_3,)), NOW).trip_ids == (trip_id,)


def test_fr_dis_01_diverted_stop_on_named_line(writer, network):
    rejected(writer, draft("diversion", line_ids=(LINE_15E,), stops=((RATO, None),)))
    rejected(writer, draft("diversion", line_ids=(LINE_3,)))
    rejected(writer, draft("diversion", line_ids=(LINE_3,), stops=((SANTOS, SANTOS),)))
    rejected(writer, draft("diversion", line_ids=(LINE_3,), stops=((SANTOS, None), (SANTOS, CAIS))))
    for alternative in (CLOSED, uuid.uuid4()):
        rejected(writer, draft("diversion", line_ids=(LINE_3,), stops=((SANTOS, alternative),)))
    # A stop served by one of the named lines is enough.
    scope = writer.scope(
        draft("diversion", line_ids=(LINE_3, LINE_15E), stops=((RATO, CAIS),)), NOW
    )
    assert scope.stops == ((RATO, CAIS),)


def test_fr_dis_01_inactive_line_rejected(writer):
    for line_id in (RETIRED, uuid.uuid4()):
        rejected(writer, draft("cancellation", line_ids=(line_id,)))
        rejected(writer, draft("diversion", line_ids=(line_id,), stops=((SANTOS, None),)))


def test_fr_dis_01_finished_or_withdrawn_trip_rejected(writer, trips):
    finished = trips.add("10:00")  # last stop 10:30, before 12:00
    withdrawn = trips.add("13:00", status="withdrawn")
    running = trips.add("11:45")  # last stop 12:15

    for trip_id in (finished, withdrawn):
        rejected(writer, draft("cancellation", trip_ids=(trip_id,)))
        rejected(writer, draft("delay", trip_ids=(trip_id,), delay_minutes=5,
                               delay_from_sequence=1))
    assert writer.scope(draft("cancellation", trip_ids=(running,)), NOW).trip_ids == (running,)


def test_fr_dis_01_window_ends_after_start(writer):
    for ends_at in ("12:00", "11:00"):
        with pytest.raises(WindowInvalid):
            writer.scope(draft("cancellation", "12:00", ends_at, line_ids=(LINE_3,)), NOW)


def test_fr_dis_04_scope_matches_trips_as_effects_do(writer, trips):
    departures = {clock: trips.add(clock) for clock in ("13:40", "14:20", "15:50", "16:05")}
    trips.add("14:30", status="withdrawn")
    trips.add("14:30", line_id=LINE_15E)

    scope = writer.scope(draft("cancellation", "14:00", "16:00", line_ids=(LINE_3,)), NOW)

    assert scope.trip_ids == tuple(sorted([departures["14:20"], departures["15:50"]]))
    assert scope.preview() == {
        "line_ids": [str(LINE_3)], "stop_ids": [],
        "trip_ids": [str(trip_id) for trip_id in scope.trip_ids],
    }


def test_fr_dis_05_scope_matches_diverted_stop_inside_window(writer, trips):
    # Santos at 13:00 (inside) and at 19:50; Rato 30 minutes later on each trip.
    inside = trips.add("13:00")
    late = trips.add("19:50")

    scope = writer.scope(
        draft("diversion", "06:00", "20:00", line_ids=(LINE_3,), stops=((SANTOS, CAIS),)), NOW
    )

    assert scope.trip_ids == tuple(sorted([inside, late]))
    assert writer.scope(
        draft("diversion", "06:00", "20:00", line_ids=(LINE_3,), stops=((RATO, CAIS),)), NOW
    ).trip_ids == (inside,)  # the 19:50 trip reaches Rato at 20:20, after the window


def test_fr_dis_01_lock_takes_lines_before_stops(writer, network, trips):
    writer.scope(
        draft("diversion", line_ids=(LINE_3,), stops=((SANTOS, CAIS),)), NOW, lock=True
    )
    assert network.locked == ["lines", "stops"]

    network.locked.clear()
    writer.scope(draft("diversion", line_ids=(LINE_3,), stops=((SANTOS, CAIS),)), NOW)
    assert network.locked == []
