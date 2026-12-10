"""Consultation reads at the nominal volume of NFR-PRF-01 (NFR-PRF-05; TD-009 and TD-010 of
add-passenger-consultation).

One database per module is seeded once with testsupport.consultation_volume and analysed. The plan
test explains the exact statements the repositories run and fails on any sequential scan of the two
large tables. It gates CI on the cause of slow reads that matters most, without depending on the
runner's speed; timing itself is measured on demand by `make test-performance`.
"""

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from typing import Any

import psycopg
import pytest

from core.disruptions.repository import LIST_DISRUPTIONS, TIMETABLE_NOTICES
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.trips.model import ProjectedPosition, TripFilter
from core.trips.repository import STOP_DEPARTURES, TripRepository
from core.trips.service import NO_ID, START_OF_DAY, TripService
from core.trips.timing import lisbon_day_bounds
from testsupport import consultation_volume as volume
from testsupport.clock import FixedClock
from testsupport.database import DatabaseFactory, TestDatabase, ensure_app_roles, require_url

pytestmark = pytest.mark.integration

START = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
LARGE_TABLES = {"trips", "trip_stop_times"}


@pytest.fixture(scope="module")
def nominal_db() -> Iterator[TestDatabase]:
    admin_url = require_url("TEST_POSTGRES_URL")
    ensure_app_roles(admin_url)
    factory = DatabaseFactory(admin_url)
    try:
        database = factory("core")
        with database.connect_owner(autocommit=True) as connection:
            connection.execute(volume.nominal_sql(START))
        yield database
    finally:
        factory.drop_all()


@pytest.fixture
def owner(nominal_db) -> Iterator[psycopg.Connection]:
    with nominal_db.connect_owner(autocommit=True) as connection:
        yield connection


def count(owner, query: str) -> int:
    return owner.execute(query).fetchone()[0]


def test_nfr_prf_05_nominal_volume_seeded_once(owner):
    counts = {
        table: count(owner, f"SELECT count(*) FROM {table}")
        for table in ("stops", "lines", "line_stops", "schedules", "schedule_trips", "trips",
                      "trip_stop_times", "disruptions")
    }
    assert counts == {
        "stops": 400, "lines": 20, "line_stops": 500, "schedules": 20, "schedule_trips": 1100,
        "trips": volume.EXPECTED_TRIPS, "trip_stop_times": volume.EXPECTED_STOP_TIMES,
        "disruptions": 40,
    }
    assert volume.EXPECTED_TRIPS == 99_000 and volume.EXPECTED_STOP_TIMES == 2_475_000
    interchanges = count(owner, "SELECT count(*) FROM (SELECT stop_id FROM line_stops"
                                " GROUP BY stop_id HAVING count(*) > 1) AS shared")
    assert interchanges == 100
    statuses = dict(owner.execute("SELECT status, count(*) FROM trips GROUP BY status").fetchall())
    assert set(statuses) == {"scheduled", "cancelled", "withdrawn"}
    closed = owner.execute(
        "SELECT count(*) FILTER (WHERE resolved_at IS NOT NULL),"
        " count(*) FILTER (WHERE withdrawn_at IS NOT NULL),"
        " count(*) FILTER (WHERE starts_at > %s) FROM disruptions", (NOW,)
    ).fetchone()
    assert closed == (10, 10, 20)  # planned and withdrawn ones start after the start date

    with pytest.raises(psycopg.errors.RaiseException, match="already holds lines"):
        owner.execute(volume.nominal_sql(START))
    assert count(owner, "SELECT count(*) FROM lines") == 20
    assert count(owner, "SELECT count(*) FROM trips") == volume.EXPECTED_TRIPS


def plan_nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("Plans", []):
        yield from plan_nodes(child)


def explain(owner, statement: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    # A client-side cursor inlines the parameters, so the planner sees the values a custom plan
    # of the endpoint's query would.
    cursor = psycopg.ClientCursor(owner)
    (plan,) = cursor.execute(f"EXPLAIN (FORMAT JSON) {statement}", params).fetchone()[0]
    return list(plan_nodes(plan["Plan"]))


def test_nfr_prf_01_consultation_queries_use_indexes(owner):
    # An interchange stop served by lines N1 and N2, and line N1.
    stop_id, line_id = owner.execute(
        "SELECT ls.stop_id, ls.line_id FROM line_stops ls JOIN lines l ON l.id = ls.line_id"
        " WHERE l.code = 'N1' AND ls.sequence = 22"
    ).fetchone()
    assert count(owner, f"SELECT count(*) FROM line_stops WHERE stop_id = '{stop_id}'") == 2
    day = START + timedelta(days=5)
    day_start, day_end = lisbon_day_bounds(day)
    statements = {
        "STOP_DEPARTURES": (STOP_DEPARTURES, {
            "stop_id": stop_id, "from": NOW + timedelta(days=10), "limit": 10,
        }),
        "TIMETABLE_NOTICES": (TIMETABLE_NOTICES, {
            "line_id": line_id, "day": day, "day_start": day_start, "day_end": day_end,
        }),
        "LIST_DISRUPTIONS": (LIST_DISRUPTIONS, {"now": NOW, "line_id": None, "stop_id": stop_id}),
    }

    for name, (statement, params) in statements.items():
        nodes = explain(owner, statement, params)
        scans = [
            node["Relation Name"] for node in nodes
            if node["Node Type"] == "Seq Scan" and node.get("Relation Name") in LARGE_TABLES
        ]
        assert scans == [], f"{name} scans {scans} sequentially"
        used = {node.get("Index Name") for node in nodes} - {None}
        assert used, f"{name} uses no index"


class RecordingCursor(psycopg.ClientCursor):
    """Records each statement with its parameters inlined, as the planner of a custom plan sees
    it, before running it."""

    statements: list[str]

    def execute(self, query, params=None, **kwargs):  # type: ignore[override]
        self.statements.append(self.mogrify(query, params))
        return super().execute(query, params, **kwargs)


class RecordingConnection:
    """The connection the repositories see: every statement they run through a cursor is kept."""

    def __init__(self, connection: psycopg.Connection):
        self.connection = connection
        self.statements: list[str] = []

    def cursor(self, **kwargs: Any) -> RecordingCursor:
        cursor = RecordingCursor(self.connection, **kwargs)
        cursor.statements = self.statements
        return cursor

    def execute(self, query: str, params: Any = None) -> Any:
        return self.cursor().execute(query, params)


def test_nfr_prf_01_projected_trip_read_uses_no_large_table_scan(owner):
    """The projected read of `make test-performance` (TD-008 of add-rolling-trip-generation): 31
    days of one line from the day after the window, limit 100. It reads no stored trip after the
    window, so the nominal seed's 90 days of trips are only probed through indexes. Then a
    projected read within the window: it also reads the keys of the line's stored trips on the
    window's days, to leave them out (TD-004)."""
    line_id = owner.execute("SELECT id FROM lines WHERE code = 'N1'").fetchone()[0]
    recording = RecordingConnection(owner)
    trips = TripService(
        TripRepository(recording), FixedClock(NOW),
        projection=TripPlanner(ScheduleRepository(recording), Outbox(recording)),
    )
    first = START + timedelta(days=7)
    filters = TripFilter(line_id=line_id, service_day_from=first,
                         service_day_to=first + timedelta(days=30), include_projected=True)

    items, position = trips.list_trips(filters, None, 100)

    assert len(items) == 100 and all(item["projected"] for item in items)
    assert items[0]["service_day"] == first.isoformat() and position is not None
    reads = [statement for statement in recording.statements if statement.startswith("SELECT")]
    assert any("FROM trips" in statement for statement in reads)  # the stored part, empty here
    assert not any(statement.startswith(TRIP_KEYS) for statement in reads)
    assert_no_large_table_scan(owner, reads)

    # The page after stored trips filled one: its projected part starts at today, in the window.
    recording.statements.clear()
    within = TripFilter(line_id=line_id, service_day_from=START,
                        service_day_to=first + timedelta(days=30), include_projected=True)
    today = ProjectedPosition(START, START_OF_DAY, NO_ID, NO_ID)

    items, position = trips.list_trips(within, today, 100)

    # The seed stores every trip of the window, so the projected trips begin after it.
    assert len(items) == 100 and all(item["projected"] for item in items)
    assert items[0]["service_day"] == first.isoformat() and position is not None
    reads = [statement for statement in recording.statements if statement.startswith("SELECT")]
    keys = [statement for statement in reads if statement.startswith(TRIP_KEYS)]
    # Read once, for the window's seven days only.
    window = (f"'{START}'", f"'{START + timedelta(days=6)}'")
    assert len(keys) == 1 and all(day in keys[0] for day in window)
    assert_no_large_table_scan(owner, reads)


# The statement of ScheduleRepository.trip_keys.
TRIP_KEYS = "SELECT schedule_trip_id, service_day FROM trips"


def assert_no_large_table_scan(owner, statements: list[str]) -> None:
    for statement in statements:
        nodes = explain(owner, statement, {})
        scans = [
            node["Relation Name"] for node in nodes
            if node["Node Type"] == "Seq Scan" and node.get("Relation Name") in LARGE_TABLES
        ]
        assert scans == [], f"{statement} scans {scans} sequentially"
