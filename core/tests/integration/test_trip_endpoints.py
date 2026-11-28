"""Trip read endpoints against a real, migrated core database (NFR-COM-03, NFR-COM-01, NFR-DAT-03;
TD-006, TD-014)."""

import uuid
from datetime import date

import pytest

from core.app import create_app
from testsupport.contracts import validate_response
from testsupport.core_seed import instant, seed_trip

pytestmark = pytest.mark.integration

TRIP_PATH = "/api/v1/trips/{trip_id}"
LIST_PATH = "/api/v1/trips"
DAY_STOPS = [("07:15", "2026-12-07T07:15:00Z"), ("07:22", "2026-12-07T07:22:00Z")]


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def seed(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


@pytest.fixture
def client(core_db):
    # The app connects with the application role, as in the deployed topology.
    return create_app(database_url=core_db.app_url).test_client()


def all_pages(client, query: dict) -> list[dict]:
    items, cursor = [], None
    while True:
        params = dict(query, **({"cursor": cursor} if cursor else {}))
        response = client.get(LIST_PATH, query_string=params)
        assert response.status_code == 200, response.json
        items.extend(response.json["items"])
        cursor = response.json["next_cursor"]
        if cursor is None:
            return items


def test_nfr_com_03_trip_found_without_authentication(client, seed):
    seeded = seed_trip(seed, service_day=date(2026, 12, 7), stop_times=DAY_STOPS, capacity=80)

    response = client.get(f"/api/v1/trips/{seeded.trip_id}")

    assert response.status_code == 200
    trip = response.json
    assert set(trip) == {
        "trip_id", "line_id", "schedule_id", "service_day", "status", "capacity", "updated_at",
        "stops",
    }
    assert (trip["trip_id"], trip["line_id"], trip["schedule_id"]) == (
        seeded.trip_id, seeded.line_id, seeded.schedule_id,
    )
    assert (trip["service_day"], trip["status"], trip["capacity"]) == (
        "2026-12-07", "scheduled", 80,
    )
    assert [stop["sequence"] for stop in trip["stops"]] == [1, 2]
    assert [stop["stop_id"] for stop in trip["stops"]] == seeded.stop_ids
    assert set(trip["stops"][0]) == {
        "sequence", "stop_id", "local_time", "scheduled_at", "expected_at", "not_served",
        "alternative_stop_id",
    }


def test_nfr_com_03_trip_not_found_returns_404(client):
    response = client.get(f"/api/v1/trips/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json["error"]["code"] == "TRIP_NOT_FOUND"


def test_nfr_dat_03_trip_past_midnight_reports_service_day_and_utc(client, seed):
    seeded = seed_trip(
        seed,
        service_day=date(2026, 10, 24),
        stop_times=[("23:50", "2026-10-24T22:50:00Z"), ("24:35", "2026-10-24T23:35:00Z")],
    )

    trip = client.get(f"/api/v1/trips/{seeded.trip_id}").json

    assert trip["service_day"] == "2026-10-24"
    assert trip["stops"][1]["local_time"] == "24:35"
    assert trip["stops"][1]["scheduled_at"] == "2026-10-24T23:35:00Z"


def test_nfr_dat_03_trip_on_dst_change_day_reports_stored_utc_instants(client, seed):
    # 01:30 on 2026-10-25 occurs twice in Europe/Lisbon; the first occurrence (WEST) is stored.
    seeded = seed_trip(
        seed,
        service_day=date(2026, 10, 25),
        stop_times=[("00:50", "2026-10-24T23:50:00Z"), ("01:30", "2026-10-25T00:30:00Z")],
    )

    trip = client.get(f"/api/v1/trips/{seeded.trip_id}").json

    scheduled = [stop["scheduled_at"] for stop in trip["stops"]]
    assert scheduled == ["2026-10-24T23:50:00Z", "2026-10-25T00:30:00Z"]
    instants = [trip["updated_at"]] + scheduled + [stop["expected_at"] for stop in trip["stops"]]
    assert all(value.endswith("Z") for value in instants)
    assert scheduled == sorted(scheduled)


def test_nfr_com_03_trips_filtered_by_line_and_service_days(client, seed):
    first = seed_trip(seed, service_day=date(2026, 12, 6), stop_times=DAY_STOPS)
    line_id = first.line_id
    inside = [
        seed_trip(seed, service_day=day, stop_times=DAY_STOPS, line_id=line_id).trip_id
        for day in (date(2026, 12, 7), date(2026, 12, 8))
    ]
    seed_trip(seed, service_day=date(2026, 12, 9), stop_times=DAY_STOPS, line_id=line_id)
    seed_trip(seed, service_day=date(2026, 12, 7), stop_times=DAY_STOPS)  # another line

    items = all_pages(
        client,
        {"line_id": line_id, "service_day_from": "2026-12-07", "service_day_to": "2026-12-08"},
    )

    assert sorted(item["trip_id"] for item in items) == sorted(inside)
    assert {item["line_id"] for item in items} == {line_id}


def test_nfr_com_03_trips_updated_since_returned_exactly_once(client, seed):
    updated = [
        "2026-10-01T09:00:00Z",
        "2026-10-01T09:01:00Z",
        # Three trips with the same instant, ordered by trip_id. With limit 2 the first page ends
        # inside this group, so the cursor must carry trip_id to return the third one.
        "2026-10-01T09:02:00Z",
        "2026-10-01T09:02:00Z",
        "2026-10-01T09:02:00Z",
        "2026-10-01T09:03:00.000001Z",
    ]
    trips = [
        (at, seed_trip(seed, service_day=date(2026, 12, 7), stop_times=DAY_STOPS, updated_at=at))
        for at in updated
    ]
    since = instant(updated[1])
    expected = sorted((instant(at), seeded.trip_id) for at, seeded in trips if instant(at) > since)

    items = all_pages(client, {"updated_since": "2026-10-01T09:01:00Z", "limit": "2"})

    assert [item["trip_id"] for item in items] == [trip_id for _, trip_id in expected]
    assert len({item["trip_id"] for item in items}) == len(items)


def test_nfr_com_03_trip_updated_while_paging_reappears_without_skips(client, seed):
    trips = [
        seed_trip(
            seed, service_day=date(2026, 12, 7), stop_times=DAY_STOPS,
            updated_at=f"2026-10-01T09:0{minute}:00Z",
        ).trip_id
        for minute in range(4)
    ]

    first_page = client.get(LIST_PATH, query_string={"limit": "2"}).json
    assert [item["trip_id"] for item in first_page["items"]] == trips[:2]

    seed.execute(
        "UPDATE trips SET updated_at = %s WHERE id = %s",
        (instant("2026-10-01T09:30:00Z"), trips[0]),
    )
    rest = all_pages(client, {"limit": "2", "cursor": first_page["next_cursor"]})

    assert [item["trip_id"] for item in rest] == [trips[2], trips[3], trips[0]]
    assert rest[-1]["updated_at"] == "2026-10-01T09:30:00Z"


def test_nfr_com_03_trip_endpoints_match_contract(client, seed, core_db):
    seeded = seed_trip(seed, service_day=date(2026, 12, 7), stop_times=DAY_STOPS)
    seed_trip(seed, service_day=date(2026, 12, 8), stop_times=DAY_STOPS, line_id=seeded.line_id)
    down = create_app(database_url="postgresql://core_app:unused@127.0.0.1:1/core_db").test_client()

    responses = [
        (TRIP_PATH, client.get(f"/api/v1/trips/{seeded.trip_id}")),
        (TRIP_PATH, client.get(f"/api/v1/trips/{uuid.uuid4()}")),
        (TRIP_PATH, client.get("/api/v1/trips/not-a-uuid")),
        (TRIP_PATH, down.get(f"/api/v1/trips/{seeded.trip_id}")),
        (LIST_PATH, client.get(LIST_PATH, query_string={"limit": "1"})),
        (LIST_PATH, client.get(LIST_PATH, query_string={"limit": "5"})),
        (LIST_PATH, client.get(LIST_PATH, query_string={"cursor": "forged"})),
        (LIST_PATH, down.get(LIST_PATH)),
    ]

    statuses = [(template, response.status_code) for template, response in responses]
    assert statuses == [
        (TRIP_PATH, 200), (TRIP_PATH, 404), (TRIP_PATH, 400), (TRIP_PATH, 503),
        (LIST_PATH, 200), (LIST_PATH, 200), (LIST_PATH, 400), (LIST_PATH, 503),
    ]
    assert responses[4][1].json["next_cursor"] is not None
    assert responses[5][1].json["next_cursor"] is None
    for template, response in responses:
        problems = validate_response(template, "get", response.status_code, response.json)
        assert problems == [], f"{template} {response.status_code}: {problems}"
