"""Trip read endpoints without a database: validation, dependency failures and snapshot mapping
(NFR-COM-03, NFR-COM-05, NFR-DAT-03; TD-006, TD-014)."""

import base64
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from core import database
from core.app import create_app
from core.trips.api import decode_cursor, encode_cursor
from core.trips.model import Position, TripFilter
from core.trips.service import TripNotFound, TripService
from testsupport.contracts import validate_response

# Nothing listens on port 1, so every connection attempt is refused at once.
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
TRIP_PATH = "/api/v1/trips/{trip_id}"
LIST_PATH = "/api/v1/trips"


def client():
    return create_app(database_url=UNREACHABLE).test_client()


def test_nfr_com_05_core_database_unavailable_returns_503():
    for url, template in ((f"/api/v1/trips/{uuid.uuid4()}", TRIP_PATH), (LIST_PATH, LIST_PATH)):
        response = client().get(url, headers={"X-Correlation-Id": "correlation-503"})

        assert response.status_code == 503, url
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert response.json["error"]["correlation_id"] == "correlation-503"
        assert validate_response(template, "get", 503, response.json) == []


def test_nfr_com_05_core_database_connection_has_timeouts(monkeypatch):
    captured = {}

    def refuse(url, **kwargs):
        captured.update(kwargs)
        raise psycopg.OperationalError("refused")

    monkeypatch.setattr(database.psycopg, "connect", refuse)
    with pytest.raises(database.DependencyUnavailable):
        with database.connect("postgresql://unused"):
            pass

    assert captured["connect_timeout"] == database.CONNECT_TIMEOUT_SECONDS
    assert f"statement_timeout={database.STATEMENT_TIMEOUT_MS}" in captured["options"]
    assert database.STATEMENT_TIMEOUT_MS < 200  # consultation budget per attempt


@pytest.mark.parametrize(
    "trip_id",
    [
        "not-a-uuid",
        "123",
        "efbbde42c22946709171afb49d8643ef",
        "{efbbde42-c229-4670-9171-afb49d8643ef}",
    ],
)
def test_nfr_com_03_malformed_trip_id_returns_400(trip_id):
    # The database is unreachable: a 400 proves the input is validated before any database access.
    response = client().get(f"/api/v1/trips/{trip_id}")

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(TRIP_PATH, "get", 400, response.json) == []


def forged_cursor(payload) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "query",
    [
        {"cursor": "not-a-cursor"},
        {"cursor": forged_cursor({"v": 2, "u": "2026-10-01T00:00:00Z", "t": str(uuid.uuid4())})},
        {"cursor": forged_cursor({"v": 1, "u": "2026-10-01T00:00:00", "t": str(uuid.uuid4())})},
        {"cursor": forged_cursor({"v": 1, "u": "2026-10-01T00:00:00+00:00", "t": "x"})},
        {"service_day_from": "2026-02-30"},
        {"service_day_to": "24-10-2026"},
        {"service_day_from": "2026-10-25", "service_day_to": "2026-10-24"},
        {"updated_since": "2026-10-24T10:00:00"},
        {"updated_since": "yesterday"},
        {"line_id": "line-3"},
        {"limit": "0"},
        {"limit": "501"},
        {"limit": "ten"},
    ],
    ids=lambda query: "&".join(f"{key}={value[:20]}" for key, value in query.items()),
)
def test_nfr_com_03_invalid_cursor_or_date_returns_400(query):
    response = client().get(LIST_PATH, query_string=query)

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(LIST_PATH, "get", 400, response.json) == []


def test_nfr_com_03_cursor_round_trip_keeps_position():
    position = Position(datetime(2026, 10, 1, 9, 0, 0, 123456, tzinfo=timezone.utc), uuid.uuid4())
    assert decode_cursor(encode_cursor(position)) == position


class FakeStore:
    def __init__(self, trips, stops):
        self.trips = trips
        self.stops = stops
        self.calls = []

    def find_trip(self, trip_id):
        return next((trip for trip in self.trips if trip["id"] == trip_id), None)

    def find_trips(self, filters, after, limit):
        self.calls.append((filters, after, limit))
        return self.trips[:limit]

    def stops_of(self, trip_ids):
        return {trip_id: self.stops.get(trip_id, []) for trip_id in trip_ids}


def trip_row(updated_at: datetime) -> dict:
    return {
        "id": uuid.uuid4(),
        "line_id": uuid.uuid4(),
        "schedule_id": uuid.uuid4(),
        "service_day": date(2026, 10, 24),
        "status": "scheduled",
        "capacity": 60,
        "updated_at": updated_at,
    }


def stop_row(sequence: int, local_minutes: int, at: datetime) -> dict:
    return {
        "sequence": sequence,
        "stop_id": uuid.uuid4(),
        "local_minutes": local_minutes,
        "scheduled_at": at,
        "expected_at": at,
        "not_served": False,
        "alternative_stop_id": None,
    }


def test_nfr_dat_03_snapshot_shows_local_time_past_midnight_and_utc_instants():
    trip = trip_row(datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc))
    lisbon_summer = timezone(timedelta(hours=1))  # WEST, as the database may return it
    stops = [
        stop_row(2, 24 * 60 + 35, datetime(2026, 10, 25, 0, 35, tzinfo=lisbon_summer)),
        stop_row(1, 23 * 60 + 50, datetime(2026, 10, 24, 22, 50, tzinfo=timezone.utc)),
    ]
    snapshot = TripService(FakeStore([trip], {trip["id"]: stops})).get_trip(trip["id"])

    assert snapshot["service_day"] == "2026-10-24"
    assert [stop["sequence"] for stop in snapshot["stops"]] == [1, 2]
    assert snapshot["stops"][1]["local_time"] == "24:35"
    assert snapshot["stops"][1]["scheduled_at"] == "2026-10-24T23:35:00Z"
    assert snapshot["updated_at"] == "2026-10-01T09:00:00Z"
    assert validate_response(TRIP_PATH, "get", 200, snapshot) == []


def test_nfr_com_03_unknown_trip_raises_trip_not_found():
    with pytest.raises(TripNotFound):
        TripService(FakeStore([], {})).get_trip(uuid.uuid4())


def test_nfr_com_03_list_returns_position_only_when_more_trips_exist():
    rows = [trip_row(datetime(2026, 10, 1, 9, minute, tzinfo=timezone.utc)) for minute in range(3)]
    store = FakeStore(rows, {})

    items, position = TripService(store).list_trips(TripFilter(), None, limit=2)
    assert [item["trip_id"] for item in items] == [str(rows[0]["id"]), str(rows[1]["id"])]
    assert position == Position(rows[1]["updated_at"], rows[1]["id"])
    assert store.calls[-1][2] == 3  # one extra row tells whether another page exists

    items, position = TripService(store).list_trips(TripFilter(), None, limit=3)
    assert len(items) == 3 and position is None
