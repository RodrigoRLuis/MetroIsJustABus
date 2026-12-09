"""Scope validation and matching of disruption registration and preview (FR-DIS-01, FR-DIS-03 to
FR-DIS-05; TD-006 of add-disruption-management), with in-memory stores. Locks, SQL and the HTTP
codes are covered by core/tests/integration/test_disruption_endpoints.py."""

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from core.disruptions.model import (
    Disruption,
    DisruptionInput,
    DisruptionNotFound,
    InvalidScope,
    Position,
    StaffFilter,
    WindowInvalid,
)
from core.disruptions.service import DisruptionService, DisruptionWriter, as_disruption
from core.schedules.model import PlannedTrip
from core.schedules.planner import stop_rows
from core.trips.timing import StopTime
from testsupport.audit import MemoryAudit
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


# The staff list and read (TD-012, TD-014) ------------------------------------------------


def stored(starts_at, ends_at=None, resolved_at=None, withdrawn_at=None) -> Disruption:
    return Disruption(
        uuid.uuid4(), "cancellation", "Line 3 does not run.", starts_at, ends_at, resolved_at,
        withdrawn_at, None, None, (LINE_3,), (), (), NOW,
    )


class StaffStore:
    """The repository's staff reads over a list already in the list's order; filters are the
    repository's job and are covered by the endpoint tests."""

    def __init__(self, items):
        self.items = items
        self.calls = []

    def staff_disruptions(self, filters, now, after, limit):
        self.calls.append((filters, now, after, limit))
        start = 0
        if after is not None:
            start = 1 + next(
                i for i, item in enumerate(self.items) if item.disruption_id == after.disruption_id
            )
        return self.items[start:start + limit]

    def find(self, disruption_id):
        return next((i for i in self.items if i.disruption_id == disruption_id), None)


def test_fr_dis_02_staff_list_status_from_derived_status():
    hour = timedelta(hours=1)
    items = [
        stored(NOW + hour),
        stored(NOW, NOW + hour),
        stored(NOW - hour),
        stored(NOW - 2 * hour, NOW),
        stored(NOW - 2 * hour, resolved_at=NOW - hour),
        stored(NOW - 3 * hour, withdrawn_at=NOW - 4 * hour),
    ]
    store = StaffStore(items)
    page, position = DisruptionService(store, FixedClock(NOW)).list_for_staff(
        StaffFilter(), None, 10
    )
    assert [item["status"] for item in page] == [
        "planned", "active", "active", "resolved", "resolved", "withdrawn",
    ]
    assert position is None
    # The store filters with the same now the items are derived with (TD-014).
    assert store.calls == [(StaffFilter(), NOW, None, 11)]


def test_fr_dis_02_staff_list_next_cursor_only_when_more():
    items = [stored(NOW - timedelta(hours=hour)) for hour in range(5)]
    service = DisruptionService(StaffStore(items), FixedClock(NOW))

    first, position = service.list_for_staff(StaffFilter(), None, 2)
    assert [item["disruption_id"] for item in first] == [str(i.disruption_id) for i in items[:2]]
    assert position == Position(items[1].starts_at, items[1].disruption_id)

    second, position = service.list_for_staff(StaffFilter(), position, 3)
    assert [item["disruption_id"] for item in second] == [str(i.disruption_id) for i in items[2:]]
    assert position is None, "exactly the rows left: no further page"

    empty, position = DisruptionService(StaffStore([]), FixedClock(NOW)).list_for_staff(
        StaffFilter(), None, 2
    )
    assert (empty, position) == ([], None)


def test_fr_dis_02_staff_read_unknown_not_found():
    withdrawn = stored(NOW + timedelta(hours=1), withdrawn_at=NOW - timedelta(hours=1))
    service = DisruptionService(StaffStore([withdrawn]), FixedClock(NOW))
    assert service.get_for_staff(withdrawn.disruption_id)["status"] == "withdrawn"
    with pytest.raises(DisruptionNotFound):
        service.get_for_staff(uuid.uuid4())


# Audit entries (FR-HIS-03; TD-002, TD-005 of add-history-and-audit) -------------------------------


class WriteStore(Network):
    """The disruption repository's writes, in memory; keys are unique as in the database."""

    def __init__(self):
        super().__init__()
        self.disruptions: dict[uuid.UUID, Disruption] = {}
        self.keys: dict[str, tuple[uuid.UUID, str]] = {}

    def limit_lock_wait(self):
        pass

    def insert_disruption(self, draft, now, idempotency_key, request_hash):
        if idempotency_key in self.keys:
            return None
        disruption_id = uuid.uuid4()
        self.disruptions[disruption_id] = as_disruption(draft, disruption_id, (), (), now)
        if idempotency_key is not None:
            self.keys[idempotency_key] = (disruption_id, request_hash)
        return disruption_id

    def find_by_key(self, idempotency_key):
        return self.keys[idempotency_key]

    def insert_scope(self, disruption_id, scope):
        self.disruptions[disruption_id] = replace(
            self.disruptions[disruption_id], line_ids=scope.line_ids, trip_ids=scope.trip_ids,
            stop_ids=tuple(stop_id for stop_id, _ in scope.stops), alternatives=scope.stops,
        )

    def find(self, disruption_id):
        return self.disruptions.get(disruption_id)

    lock = find

    def link_trips(self, disruption_id, trip_ids):
        found = self.disruptions[disruption_id]
        linked = tuple(sorted(set(found.trip_ids) | set(trip_ids)))
        self.disruptions[disruption_id] = replace(found, trip_ids=linked)

    def update_disruption(self, disruption_id, changes, now):
        self.disruptions[disruption_id] = replace(
            self.disruptions[disruption_id], **changes, updated_at=now
        )


class RecordingRebuild:
    def __init__(self):
        self.calls: list[tuple] = []

    def rebuild(self, trip_ids, cause_disruption_id, now, correlation_id):
        self.calls.append((tuple(trip_ids), cause_disruption_id, now, correlation_id))


class MemoryOutbox:
    def __init__(self):
        self.events: list[dict] = []

    def append(self, event):
        self.events.append(event)


@pytest.fixture
def recording(trips):
    """A writer with every collaborator recorded, at NOW on a clock the test moves."""
    clock, outbox, audit = FixedClock(NOW), MemoryOutbox(), MemoryAudit()
    store = WriteStore()
    writer = DisruptionWriter(store, trips, clock, RecordingRebuild(), outbox, audit)
    return writer, clock, outbox, audit


def test_fr_his_03_disruption_commands_record_one_entry_each(recording, trips):
    writer, clock, outbox, audit = recording
    trips.add("13:00")
    first = writer.register(draft("cancellation", "12:30", "18:00", line_ids=(LINE_3,)), None,
                            None, "cid-register")
    first_id = uuid.UUID(first["disruption_id"])
    clock.advance(60)
    updated = writer.update(first_id, {"description": "Road works on Rua do Alecrim"}, "cid-update")
    clock.advance(60)
    resolved = writer.resolve(first_id, "cid-resolve")
    second = writer.register(draft("cancellation", "14:00", line_ids=(LINE_15E,)), None, None,
                             "cid-register-2")
    clock.advance(60)
    withdrawn = writer.withdraw(uuid.UUID(second["disruption_id"]), "cid-withdraw")

    assert [entry.action for entry in audit.entries] == [
        "registered", "updated", "resolved", "registered", "withdrawn",
    ]
    snapshots = [first, updated, resolved, second, withdrawn]
    for entry, event, snapshot in zip(audit.entries, outbox.events, snapshots, strict=True):
        assert entry.entity_type == "disruption"
        assert entry.entity_id == snapshot["disruption_id"]
        assert entry.snapshot == snapshot == event["data"]
        assert event["event_type"] == f"core.disruption.{entry.action}"
        assert entry.occurred_at.isoformat() == event["occurred_at"]
        assert entry.correlation_id == event["correlation_id"]


def test_fr_his_03_replayed_registration_records_nothing(recording):
    writer, clock, outbox, audit = recording
    body = draft("cancellation", "12:30", "18:00", line_ids=(LINE_3,))
    first = writer.register(body, "k1", "hash-1", "cid-1")
    clock.advance(60)

    again = writer.register(body, "k1", "hash-1", "cid-2")
    first_id = uuid.UUID(first["disruption_id"])
    unchanged = writer.update(first_id, {"description": "Road works"}, "cid-3")

    assert again["disruption_id"] == unchanged["disruption_id"] == first["disruption_id"]
    assert [entry.action for entry in audit.entries] == ["registered"]
    assert len(outbox.events) == 1


def test_fr_his_03_preview_records_nothing(writer, trips):
    trips.add("13:00")
    audit = MemoryAudit()
    writer.audit = audit

    preview = writer.preview(draft("cancellation", "12:30", "18:00", line_ids=(LINE_3,)))

    assert len(preview["trip_ids"]) == 1
    assert audit.entries == []
