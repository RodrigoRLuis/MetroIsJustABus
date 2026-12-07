"""Network service rules without a database (FR-NET-01, FR-NET-02, FR-NET-05, FR-NET-06; TD-001,
TD-004, TD-009). The store is an in-memory stand-in; locks and SQL are covered by the integration
tests in core/tests/integration/test_network_endpoints.py."""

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
    Stop,
    StopNotActive,
)
from core.network.service import NetworkService
from testsupport.clock import FixedClock

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
CID = "3c0a6f9e-2b7d-4e51-8a3f-9d6c1b2e4f70"


class MemoryStore:
    def __init__(self):
        self.stops: dict[uuid.UUID, Stop] = {}
        self.lines: dict[uuid.UUID, Line] = {}
        self.in_use: set[uuid.UUID] = set()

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

    def update_line(self, line_id, code, name, now):
        self.lines[line_id] = replace(self.lines[line_id], code=code, name=name, updated_at=now)

    def replace_line_stops(self, line_id, stop_ids):
        self.lines[line_id] = replace(self.lines[line_id], stop_ids=tuple(stop_ids))

    def mark_outdated_schedules(self, line_id):
        pass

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
def service(store, clock, outbox):
    return NetworkService(store, clock, outbox)


def stops(service, count):
    return [service.create_stop(f"Stop {i}", 38.7, -9.1, CID).stop_id for i in range(count)]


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


# Lines -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("pattern", ["ABBC", "AAB", "ABCC"])
def test_fr_net_05_adjacent_repeated_stop_rejected(service, outbox, pattern):
    named = dict(zip("ABC", stops(service, 3)))
    events_before = len(outbox.events)

    with pytest.raises(InvalidNetworkData):
        service.create_line("7", "Seven", [named[c] for c in pattern], CID)

    assert len(outbox.events) == events_before


@pytest.mark.parametrize("pattern", ["ABCA", "ABCBD"], ids=["circular", "out-and-back"])
def test_fr_net_05_circular_and_out_and_back_sequences_accepted(service, pattern):
    named = dict(zip("ABCD", stops(service, 4)))

    line = service.create_line(f" {pattern} ", "Line", [named[c] for c in pattern], CID)

    assert line.code == pattern
    assert line.stop_ids == tuple(named[c] for c in pattern)
    assert [s["sequence"] for s in line.snapshot()["stops"]] == list(range(1, len(pattern) + 1))


def test_fr_net_05_sequence_with_deactivated_or_unknown_stop_rejected(service):
    a, b = stops(service, 2)
    service.deactivate_stop(b, CID)

    for sequence in ([a, b], [a, uuid.uuid4()]):
        with pytest.raises(StopNotActive):
            service.create_line("7", "Seven", sequence, CID)


def test_fr_net_06_line_update_without_change_writes_no_event(service, outbox, clock):
    a, b = stops(service, 2)
    line = service.create_line("15E", "Algés", [a, b], CID)
    events_before = len(outbox.events)
    clock.advance(60)

    same = service.update_line(
        line.line_id, {"code": " 15E", "name": "Algés ", "stop_ids": [a, b]}, CID
    )

    assert same == line
    assert len(outbox.events) == events_before

    recased = service.update_line(line.line_id, {"code": "15e"}, CID)
    assert (recased.code, recased.updated_at) == ("15e", clock())
    assert outbox.events[-1]["event_type"] == "core.line.updated"
    assert outbox.events[-1]["data"] == recased.snapshot()
