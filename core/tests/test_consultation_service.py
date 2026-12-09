"""Passenger consultation rules without a database (FR-INF-01..03, FR-INF-07, FR-INF-08; TD-002 and
TD-005 of add-passenger-consultation). The stores are in-memory stand-ins; the SQL is covered by
core/tests/integration/test_consultation_endpoints.py."""

import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.disruptions.model import Disruption
from core.disruptions.service import derived_status
from core.network.model import ACTIVE, DEACTIVATED, Line, LineNotFound, LineStop, Stop, StopNotFound
from core.network.service import NetworkService

NOW = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)


class ConsultationStore:
    """The network reads of NetworkStore, over plain dictionaries."""

    def __init__(self):
        self.stops: dict[uuid.UUID, Stop] = {}
        self.lines: dict[uuid.UUID, Line] = {}

    def add_stop(self, name: str, status: str = ACTIVE) -> Stop:
        stop = Stop(uuid.uuid4(), name, Decimal("38.7"), Decimal("-9.1"), status, NOW)
        self.stops[stop.stop_id] = stop
        return stop

    def add_line(self, code: str, stops: list[Stop], status: str = ACTIVE) -> Line:
        sequence = tuple(LineStop(stop.stop_id, 5 * index) for index, stop in enumerate(stops))
        line = Line(uuid.uuid4(), code, f"Line {code}", status, sequence, NOW)
        self.lines[line.line_id] = line
        return line

    def list_lines(self, status):
        lines = [line for line in self.lines.values() if status in (None, line.status)]
        return sorted(lines, key=lambda line: line.code)

    def find_line_or_none(self, line_id):
        return self.lines.get(line_id)

    def list_stops(self, status):
        stops = [stop for stop in self.stops.values() if status in (None, stop.status)]
        return sorted(stops, key=lambda stop: stop.name)

    def search_stops(self, name):
        return [stop for stop in self.list_stops(ACTIVE) if name.lower() in stop.name.lower()]

    def find_stop(self, stop_id):
        return self.stops.get(stop_id)

    def active_lines_serving(self, stop_id):
        # Deliberately ignores the stop's own status, so the service's rule is what is tested.
        return [
            line.line_id
            for line in self.list_lines(ACTIVE)
            if any(item.stop_id == stop_id for item in line.stops)
        ]


@pytest.fixture
def store():
    return ConsultationStore()


@pytest.fixture
def network(store):
    # Public reads need neither outbox nor planner.
    return NetworkService(store, lambda: NOW, outbox=None, trips=None)


def test_fr_inf_02_deactivated_line_returned_by_id_not_listed(store, network):
    stops = [store.add_stop("Cais do Sodré"), store.add_stop("Santos")]
    active = store.add_line("3", stops)
    deactivated = store.add_line("12", stops, status=DEACTIVATED)

    assert [line.code for line in network.public_lines()] == ["3"]
    assert network.public_line(deactivated.line_id).status == DEACTIVATED
    assert network.public_line(deactivated.line_id).stops == deactivated.stops
    assert network.public_line(active.line_id) == active
    with pytest.raises(LineNotFound):
        network.public_line(uuid.uuid4())


def test_fr_inf_03_deactivated_stop_has_no_lines(store, network):
    santos = store.add_stop("Santos")
    belem = store.add_stop("Belém")
    line = store.add_line("15E", [santos, belem])
    # Inconsistent on purpose: an active line still names the stop after its deactivation.
    store.stops[belem.stop_id] = replace(belem, status=DEACTIVATED)

    stop, line_ids = network.public_stop(belem.stop_id)
    assert (stop.status, line_ids) == (DEACTIVATED, [])
    assert network.public_stop(santos.stop_id) == (santos, [line.line_id])
    assert [stop.name for stop in network.public_stops(None)] == ["Santos"]
    assert [stop.name for stop in network.public_stops("bel")] == []
    with pytest.raises(StopNotFound):
        network.public_stop(uuid.uuid4())


def disruption(starts_at, ends_at=None, resolved_at=None, withdrawn_at=None) -> Disruption:
    return Disruption(
        uuid.uuid4(), "cancellation", "Line 3 does not run.", starts_at, ends_at, resolved_at,
        withdrawn_at, None, None, (), (), (), NOW,
    )


def test_fr_inf_08_disruption_status_derived():
    hour = timedelta(hours=1)
    cases = {
        "withdrawn": (disruption(NOW - hour, withdrawn_at=NOW - hour / 2), "withdrawn"),
        "withdrawn before start": (disruption(NOW + hour, withdrawn_at=NOW - hour), "withdrawn"),
        "resolved by staff": (disruption(NOW - hour, resolved_at=NOW - hour / 2), "resolved"),
        "resolved, window still open": (
            disruption(NOW - hour, NOW + hour, resolved_at=NOW - hour / 2), "resolved"
        ),
        "window ended, no staff action": (disruption(NOW - 2 * hour, NOW - hour), "resolved"),
        "planned": (disruption(NOW + hour, NOW + 2 * hour), "planned"),
        "active, no end": (disruption(NOW - hour), "active"),
        "active, end ahead": (disruption(NOW - hour, NOW + hour), "active"),
        "now == starts_at": (disruption(NOW, NOW + hour), "active"),
        "now == ends_at": (disruption(NOW - hour, NOW), "resolved"),
    }
    for name, (item, expected) in cases.items():
        assert derived_status(item, NOW) == expected, name
