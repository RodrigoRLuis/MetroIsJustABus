"""Network service rules without a database (FR-NET-01, FR-NET-02, FR-NET-05, FR-NET-06; TD-001,
TD-004, TD-008, TD-009). The store is an in-memory stand-in; locks and SQL are covered by the
integration tests in core/tests/integration/test_network_endpoints.py."""

import uuid
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.network.model import (
    ACTIVE,
    DEACTIVATED,
    InvalidNetworkData,
    Line,
    LineStop,
    Stop,
    StopNotActive,
)
from core.network.service import NetworkService
from core.trips.timing import lisbon_date
from platform_common.events import validate_event
from testsupport.audit import MemoryAudit
from testsupport.clock import FixedClock

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
CID = "3c0a6f9e-2b7d-4e51-8a3f-9d6c1b2e4f70"


class MemoryStore:
    def __init__(self):
        self.stops: dict[uuid.UUID, Stop] = {}
        self.lines: dict[uuid.UUID, Line] = {}
        self.in_use: set[uuid.UUID] = set()

    def limit_lock_wait(self):
        pass  # Lock waits exist only in the database (TD-012); integration tests cover them.

    def insert_stop(self, name, latitude, longitude, now):
        stop = Stop(uuid.uuid4(), name, latitude, longitude, ACTIVE, now)
        self.stops[stop.stop_id] = stop
        return stop

    def lock_stop(self, stop_id):
        return self.stops.get(stop_id)

    def update_stop(self, stop_id, name, latitude, longitude, now):
        stop = replace(
            self.stops[stop_id], name=name, latitude=latitude, longitude=longitude, updated_at=now
        )
        self.stops[stop_id] = stop
        return stop

    def deactivate_stop(self, stop_id, now):
        self.stops[stop_id] = replace(self.stops[stop_id], status=DEACTIVATED, updated_at=now)
        return self.stops[stop_id]

    def stop_in_use(self, stop_id, now):
        return stop_id in self.in_use

    def list_stops(self, status):
        return [stop for stop in self.stops.values() if status in (None, stop.status)]

    def share_lock_stops(self, stop_ids):
        return {i: self.stops[i].status for i in stop_ids if i in self.stops}

    def insert_line(self, code, name, now):
        line = Line(uuid.uuid4(), code, name, ACTIVE, (), now)
        self.lines[line.line_id] = line
        return line.line_id

    def lock_line(self, line_id):
        return self.lines.get(line_id)

    def find_line(self, line_id):
        return self.lines[line_id]

    def update_line(self, line_id, name, now):
        self.lines[line_id] = replace(self.lines[line_id], name=name, updated_at=now)

    def replace_line_stops(self, line_id, stops):
        self.lines[line_id] = replace(self.lines[line_id], stops=tuple(stops))

    def deactivate_line(self, line_id, now):
        self.lines[line_id] = replace(self.lines[line_id], status=DEACTIVATED, updated_at=now)

    def line_in_use(self, line_id, now):
        return line_id in self.in_use

    def list_lines(self, status):
        return [line for line in self.lines.values() if status in (None, line.status)]


class MemoryOutbox:
    def __init__(self):
        self.events: list[dict] = []

    def append(self, event):
        self.events.append(event)


class FakePlanner:
    """Records which lines the service asked to recompute (TD-003 of add-schedules-and-trips)."""

    def __init__(self):
        self.recomputed: list[tuple] = []
        self.locked: list[tuple] = []

    def lock_trips(self, line_id, first, last=None):
        self.locked.append((line_id, first, last))

    def recompute_line(self, line_id, now, correlation_id):
        self.recomputed.append((line_id, now, correlation_id))


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def outbox():
    return MemoryOutbox()


@pytest.fixture
def planner():
    return FakePlanner()


@pytest.fixture
def audit():
    return MemoryAudit()


@pytest.fixture
def service(store, clock, outbox, planner, audit):
    return NetworkService(store, clock, outbox, planner, audit)


def stops(service, count):
    return [service.create_stop(f"Stop {i}", 38.7, -9.1, CID).stop_id for i in range(count)]


def timed(stop_ids, minutes=None):
    """Stops of a line request: (stop_id, travel_minutes), 5 minutes apart unless given."""
    return list(zip(stop_ids, minutes or [5 * index for index in range(len(stop_ids))]))


# Stops -----------------------------------------------------------------------------------------


def test_fr_net_01_create_stop_trims_name(service, outbox):
    stop = service.create_stop("  Praça do Comércio ", 38.707751, -9.136592, CID)

    assert stop.name == "Praça do Comércio"
    assert (stop.latitude, stop.longitude) == (Decimal("38.707751"), Decimal("-9.136592"))
    assert (stop.status, stop.updated_at) == (ACTIVE, NOW)
    [event] = outbox.events
    assert event["event_type"] == "core.stop.created"
    assert event["data"] == stop.snapshot()
    assert event["correlation_id"] == CID
    assert event["occurred_at"] == NOW.isoformat()


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_fr_net_05_blank_or_long_stop_name_rejected(service, outbox, name):
    with pytest.raises(InvalidNetworkData):
        service.create_stop(name, 38.7, -9.1, CID)
    assert outbox.events == []


def test_fr_net_06_stop_update_without_change_writes_no_event(service, outbox, clock):
    stop = service.create_stop("Rossio", 38.714, -9.139, CID)
    clock.advance(60)

    # Equal after trimming, and equal at the stored precision of six decimals.
    same = service.update_stop(
        stop.stop_id, {"name": " Rossio ", "latitude": 38.7140000001, "longitude": -9.139}, CID
    )

    assert same == stop
    assert len(outbox.events) == 1

    renamed = service.update_stop(stop.stop_id, {"name": "Rossio Sul"}, CID)
    assert renamed.updated_at == clock()
    assert [e["event_type"] for e in outbox.events][-1] == "core.stop.updated"
    assert len(outbox.events) == 2


def test_fr_net_01_update_deactivated_stop_rejected(service, outbox):
    [stop_id] = stops(service, 1)
    service.deactivate_stop(stop_id, CID)

    with pytest.raises(StopNotActive):
        service.update_stop(stop_id, {"name": "Other"}, CID)
    assert [e["event_type"] for e in outbox.events][-1] == "core.stop.deactivated"


def test_fr_net_01_repeated_stop_deactivation_writes_no_event(service, outbox, clock):
    [stop_id] = stops(service, 1)
    first = service.deactivate_stop(stop_id, CID)
    clock.advance(60)

    second = service.deactivate_stop(stop_id, CID)

    assert second == first
    assert second.updated_at == NOW
    types = [event["event_type"] for event in outbox.events]
    assert types == ["core.stop.created", "core.stop.deactivated"]



def test_fr_net_06_network_events_use_version_2(service, outbox):
    a, b, c = stops(service, 3)
    service.update_stop(c, {"name": "Renamed"}, CID)
    line = service.create_line("28", "Martim Moniz", timed([a, b]), CID)
    service.update_line(line.line_id, {"name": "Prazeres"}, CID)
    service.deactivate_line(line.line_id, CID)
    service.deactivate_stop(c, CID)

    assert {event["event_type"] for event in outbox.events} == {
        f"core.{entity}.{action}"
        for entity in ("stop", "line")
        for action in ("created", "updated", "deactivated")
    }
    for event in outbox.events:
        assert event["event_version"] == 2, event["event_type"]
        validate_event(event)

# Lines -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("pattern", ["ABBC", "AAB", "ABCC"])
def test_fr_net_05_adjacent_repeated_stop_rejected(service, outbox, pattern):
    named = dict(zip("ABC", stops(service, 3)))
    events_before = len(outbox.events)

    with pytest.raises(InvalidNetworkData):
        service.create_line("7", "Seven", timed([named[c] for c in pattern]), CID)

    assert len(outbox.events) == events_before


@pytest.mark.parametrize("pattern", ["ABCA", "ABCBD"], ids=["circular", "out-and-back"])
def test_fr_net_05_circular_and_out_and_back_sequences_accepted(service, pattern):
    named = dict(zip("ABCD", stops(service, 4)))

    sent = timed([named[c] for c in pattern])
    line = service.create_line(f" {pattern} ", "Line", sent, CID)

    assert line.code == pattern
    assert line.stops == tuple(LineStop(*stop) for stop in sent)
    snapshot = line.snapshot()["stops"]
    assert [s["sequence"] for s in snapshot] == list(range(1, len(pattern) + 1))
    assert [s["travel_minutes"] for s in snapshot] == [5 * i for i in range(len(pattern))]


@pytest.mark.parametrize(
    "minutes",
    [
        [2, 5, 9], [0, 5, 3], [0, 2.5, 6], [0, "4", 6], [0, True, 6], [True, 4, 6], [0, None, 6],
        [0, 30, 1441],
    ],
    ids=[
        "first-not-0", "decreasing", "decimal", "string", "boolean", "boolean-first", "null",
        "above-24-hours",
    ],
)
def test_fr_net_05_invalid_travel_times_rejected(service, store, outbox, minutes):
    a, b, c = stops(service, 3)
    line = service.create_line("15E", "Algés", timed([a, b, c]), CID)
    events_before = len(outbox.events)

    with pytest.raises(InvalidNetworkData):
        service.create_line("7", "Seven", timed([a, b, c], minutes), CID)
    with pytest.raises(InvalidNetworkData):
        service.update_line(line.line_id, {"stops": timed([a, b, c], minutes)}, CID)

    assert len(store.lines) == 1
    assert store.lines[line.line_id] == line
    assert len(outbox.events) == events_before


def test_fr_net_05_equal_travel_times_accepted(service):
    sent = timed(stops(service, 4), [0, 3, 3, 7])

    line = service.create_line("7", "Seven", sent, CID)

    assert [s["travel_minutes"] for s in line.snapshot()["stops"]] == [0, 3, 3, 7]


def test_fr_net_05_travel_time_of_24_hours_accepted(service):
    sent = timed(stops(service, 3), [0, 30, 1440])

    line = service.create_line("7", "Seven", sent, CID)

    assert [s["travel_minutes"] for s in line.snapshot()["stops"]] == [0, 30, 1440]


def test_fr_net_05_sequence_with_deactivated_or_unknown_stop_rejected(service):
    a, b = stops(service, 2)
    service.deactivate_stop(b, CID)

    for sequence in ([a, b], [a, uuid.uuid4()]):
        with pytest.raises(StopNotActive):
            service.create_line("7", "Seven", timed(sequence), CID)


def test_fr_net_06_line_update_without_change_writes_no_event(service, outbox, clock):
    a, b = stops(service, 2)
    line = service.create_line("15E", "Algés", timed([a, b], [0, 4]), CID)
    events_before = len(outbox.events)
    clock.advance(60)

    # Equal after trimming, travel times included.
    same = service.update_line(
        line.line_id, {"name": "Algés ", "stops": timed([a, b], [0, 4])}, CID
    )

    assert same == line
    assert len(outbox.events) == events_before

    retimed = service.update_line(line.line_id, {"stops": timed([a, b], [0, 6])}, CID)
    assert (retimed.stops, retimed.updated_at) == ((LineStop(a, 0), LineStop(b, 6)), clock())
    assert len(outbox.events) == events_before + 1
    assert outbox.events[-1]["event_type"] == "core.line.updated"

    renamed = service.update_line(line.line_id, {"name": "Belém"}, CID)
    assert (renamed.code, renamed.name, renamed.updated_at) == ("15E", "Belém", clock())
    assert outbox.events[-1]["event_type"] == "core.line.updated"
    assert outbox.events[-1]["data"] == renamed.snapshot()


def test_fr_net_07_rename_does_not_recompute(service, planner, clock):
    a, b, c = stops(service, 3)
    line = service.create_line("15E", "Algés", timed([a, b, c], [0, 40, 75]), CID)
    clock.advance(60)

    service.update_line(line.line_id, {"name": "Belém"}, CID)
    service.update_line(line.line_id, {"stops": timed([a, b, c], [0, 40, 75])}, CID)
    assert planner.recomputed == planner.locked == []

    service.update_line(line.line_id, {"stops": timed([a, b, c], [0, 45, 75])}, CID)
    service.update_line(line.line_id, {"stops": timed([a, c], [0, 45])}, CID)
    assert planner.recomputed == [(line.line_id, clock(), CID)] * 2
    # The trips are locked from today before the recompute reads now (TD-007).
    assert planner.locked == [(line.line_id, lisbon_date(clock()), None)] * 2


# Audit entries (FR-HIS-03; TD-002, TD-005 of add-history-and-audit) -------------------------------


def test_fr_his_03_network_commands_record_one_entry_each(service, outbox, audit, clock):
    rato = service.create_stop("Rato", 38.72, -9.154, CID)
    other = service.create_stop("Amoreiras", 38.723, -9.161, CID)
    clock.advance(60)
    rato = service.update_stop(rato.stop_id, {"name": "Largo do Rato"}, CID)
    pair = [rato.stop_id, other.stop_id]
    line = service.create_line("74", "Rato - Amoreiras", timed(pair), CID)
    line = service.update_line(line.line_id, {"stops": timed(pair, [0, 7])}, CID)
    line = service.deactivate_line(line.line_id, CID)
    rato = service.deactivate_stop(rato.stop_id, CID)

    assert audit.actions() == [
        ("stop", "created"), ("stop", "created"), ("stop", "updated"), ("line", "created"),
        ("line", "updated"), ("line", "deactivated"), ("stop", "deactivated"),
    ]
    # Each entry carries the same snapshot, instant and correlation id as the command's event.
    for entry, event in zip(audit.entries, outbox.events, strict=True):
        assert event["event_type"] == f"core.{entry.entity_type}.{entry.action}"
        assert entry.snapshot == event["data"]
        assert entry.occurred_at.isoformat() == event["occurred_at"]
        assert entry.correlation_id == event["correlation_id"] == CID
        assert entry.entity_id == event["data"][f"{entry.entity_type}_id"]
    assert audit.entries[-1].snapshot == rato.snapshot()
    assert audit.entries[-2].snapshot == line.snapshot()


def test_fr_his_03_network_no_op_records_nothing(service, audit, clock):
    a, b = stops(service, 2)
    line = service.create_line("15E", "Algés", timed([a, b], [0, 4]), CID)
    recorded = len(audit.entries)
    clock.advance(60)

    service.update_stop(a, {"name": "Stop 0", "latitude": 38.7, "longitude": -9.1}, CID)
    service.update_line(line.line_id, {"name": "Algés", "stops": timed([a, b], [0, 4])}, CID)
    service.deactivate_line(line.line_id, CID)
    service.deactivate_line(line.line_id, CID)
    service.deactivate_stop(a, CID)
    service.deactivate_stop(a, CID)

    assert audit.actions()[recorded:] == [("line", "deactivated"), ("stop", "deactivated")]
