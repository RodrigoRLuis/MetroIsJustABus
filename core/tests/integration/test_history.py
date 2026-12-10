"""Core keeps its operational history (FR-HIS-01, NFR-DAT-03; TD-010 of add-history-and-audit):
acceptance tests through the API, with the clock moved by hand. The behaviour comes from earlier
changes (TD-016 of add-core-schema-and-contracts, TD-004 of add-schedules-and-trips, TD-003 of
add-disruption-management); these tests prove it for the cases no other test covers. Every response
is checked against core-v1.yaml.
"""

import uuid
from datetime import datetime

import pytest

from core.app import create_app
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response
from testsupport.core_api import LINES, STOPS, new_line, new_stops

pytestmark = pytest.mark.integration

SCHEDULES = "/api/v1/admin/schedules"
DISRUPTIONS = "/api/v1/admin/disruptions"
TRIP = "/api/v1/trips/{trip_id}"
EVERY_DAY = [1, 2, 3, 4, 5, 6, 7]


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(utc("2026-12-01T09:00:00Z"))


@pytest.fixture
def client(core_db, clock):
    return create_app(database_url=core_db.app_url, clock=clock).test_client()


@pytest.fixture
def staff(client, clock):
    """Fresh staff headers at the clock's current instant: tests move the clock by days, past
    the token's 30 minutes."""

    def headers() -> dict:
        issuer = client.application.extensions["core.token_issuer"]
        token = issuer.issue(uuid.uuid4(), "staff", clock())
        return {"Authorization": f"Bearer {token}"}

    return headers


def ok(response, path: str, method: str = "get", status: int = 200) -> dict:
    assert response.status_code == status, response.get_data(as_text=True)
    assert validate_response(path, method, status, response.json) == []
    return response.json


def trip(client, trip_id: str) -> dict:
    return ok(client.get(TRIP.format(trip_id=trip_id)), TRIP)


def published(client, staff, line_id: str, valid_from: str, valid_to: str, departures: list[str],
              priority: int = 0) -> str:
    body = {
        "line_id": line_id, "name": f"Priority {priority}", "days_of_week": EVERY_DAY,
        "valid_from": valid_from, "valid_to": valid_to, "priority": priority,
        "trips": [{"departure": departure, "capacity": 60} for departure in departures],
    }
    created = ok(client.post(SCHEDULES, json=body, headers=staff()), SCHEDULES, "post", 201)
    path = f"{SCHEDULES}/{created['schedule_id']}/publication"
    ok(client.post(path, headers=staff()), f"{SCHEDULES}/{{schedule_id}}/publication", "post")
    return created["schedule_id"]


def trips_of(client, line_id: str, day: str) -> list[dict]:
    query = {"line_id": line_id, "service_day_from": day, "service_day_to": day}
    page = ok(client.get("/api/v1/trips", query_string=query), "/api/v1/trips")
    return sorted(page["items"], key=lambda item: item["stops"][0]["scheduled_at"])


def test_fr_his_01_withdrawn_schedule_keeps_its_trips(client, staff, clock):
    # Published before the first run leaves, so the 7-day window (ADR-015) holds all three days.
    clock.now = utc("2026-12-06T05:00:00Z")
    line_id = new_line(client, staff(), new_stops(client, staff(), 2), minutes=[0, 20])
    schedule_id = published(client, staff, line_id, "2026-12-06", "2026-12-08", ["07:15"])
    clock.now = utc("2026-12-07T10:00:00Z")
    (yesterday,) = trips_of(client, line_id, "2026-12-06")
    (tomorrow,) = trips_of(client, line_id, "2026-12-08")

    ok(client.post(f"{SCHEDULES}/{schedule_id}/withdrawal", headers=staff()),
       f"{SCHEDULES}/{{schedule_id}}/withdrawal", "post")

    assert trip(client, yesterday["trip_id"]) == yesterday
    after = trip(client, tomorrow["trip_id"])
    assert after["status"] == "withdrawn"
    assert after["stops"] == tomorrow["stops"]


def test_fr_his_01_line_edit_keeps_started_trip_past_midnight(client, staff, clock):
    # The 23:30 run of service day 2026-12-07 passes its second stop at 24:10 (00:10Z the next
    # day, Lisbon is UTC in December) and is under way at 00:15Z when the line is edited. Published
    # on 2026-12-02, so the 7-day window (ADR-015) holds both days.
    clock.now = utc("2026-12-02T09:00:00Z")
    stop_ids = new_stops(client, staff(), 3)
    line_id = new_line(client, staff(), stop_ids, minutes=[0, 40, 75])
    published(client, staff, line_id, "2026-12-07", "2026-12-08", ["23:30"])
    (started,) = trips_of(client, line_id, "2026-12-07")
    (next_day,) = trips_of(client, line_id, "2026-12-08")
    assert [stop["local_time"] for stop in started["stops"]] == ["23:30", "24:10", "24:45"]
    assert started["stops"][1]["scheduled_at"] == "2026-12-08T00:10:00Z"
    clock.now = utc("2026-12-08T00:15:00Z")

    body = {"stops": [{"stop_id": stop_id, "travel_minutes": minutes}
                      for stop_id, minutes in zip(stop_ids, [0, 45, 75])]}
    path = f"{LINES}/{line_id}"
    ok(client.patch(path, json=body, headers=staff()), f"{LINES}/{{line_id}}", "patch")

    assert trip(client, started["trip_id"]) == started
    later = trip(client, next_day["trip_id"])
    assert [stop["local_time"] for stop in later["stops"]] == ["23:30", "24:15", "24:45"]


def test_fr_his_01_schedule_change_keeps_started_trip_across_dst(client, staff, clock):
    # 00:50 on the day the clocks go back is 23:50Z the evening before. Stop times are wall-clock
    # minutes after local midnight (TD-001 of add-schedules-and-trips), so the last stop is at
    # 02:20 local, after the change at 01:00Z, which is 02:20Z.
    clock.now = utc("2026-10-20T09:00:00Z")
    line_id = new_line(client, staff(), new_stops(client, staff(), 3), minutes=[0, 45, 90])
    published(client, staff, line_id, "2026-10-25", "2026-10-25", ["00:50"])
    (started,) = trips_of(client, line_id, "2026-10-25")
    assert started["stops"][0]["scheduled_at"] == "2026-10-24T23:50:00Z"
    assert started["stops"][-1]["scheduled_at"] == "2026-10-25T02:20:00Z"
    clock.now = utc("2026-10-25T00:20:00Z")

    published(client, staff, line_id, "2026-10-25", "2026-10-25", ["00:50", "09:00"], priority=1)

    assert trip(client, started["trip_id"]) == started


def test_fr_his_01_disruption_after_trip_finished_changes_nothing(client, staff, clock):
    line_id = new_line(client, staff(), new_stops(client, staff(), 2), minutes=[0, 20])
    published(client, staff, line_id, "2026-12-07", "2026-12-07", ["10:00", "12:00"])
    clock.now = utc("2026-12-07T11:00:00Z")
    finished, later = trips_of(client, line_id, "2026-12-07")
    assert finished["stops"][-1]["expected_at"] == "2026-12-07T10:20:00Z"

    body = {"type": "cancellation", "description": "Line cancelled from 10:00.",
            "starts_at": "2026-12-07T10:00:00Z", "line_ids": [line_id]}
    registered = ok(client.post(DISRUPTIONS, json=body, headers=staff()), DISRUPTIONS, "post",
                    201)

    assert trip(client, finished["trip_id"]) == finished
    assert registered["trip_ids"] == [later["trip_id"]]
    assert trip(client, later["trip_id"])["status"] == "cancelled"


def test_fr_his_01_resolved_and_withdrawn_disruptions_stay_readable(client, staff, clock):
    line_id = new_line(client, staff(), new_stops(client, staff(), 2), minutes=[0, 20])
    body = {"type": "cancellation", "description": "Line 74 does not run.",
            "starts_at": "2026-12-02T00:00:00Z", "ends_at": "2026-12-03T00:00:00Z",
            "line_ids": [line_id]}
    resolved = ok(client.post(DISRUPTIONS, json=body, headers=staff()), DISRUPTIONS, "post", 201)
    withdrawn = ok(client.post(DISRUPTIONS, json=body, headers=staff()), DISRUPTIONS, "post", 201)
    clock.now = utc("2026-12-02T08:00:00Z")
    closed_at = "2026-12-02T08:00:00Z"
    one = f"{DISRUPTIONS}/{{disruption_id}}"
    ok(client.post(f"{DISRUPTIONS}/{resolved['disruption_id']}/resolution", headers=staff()),
       f"{one}/resolution", "post")
    ok(client.post(f"{DISRUPTIONS}/{withdrawn['disruption_id']}/withdrawal", headers=staff()),
       f"{one}/withdrawal", "post")
    clock.now = utc("2027-01-15T09:00:00Z")

    for registered, status, field in ((resolved, "resolved", "resolved_at"),
                                      (withdrawn, "withdrawn", "withdrawn_at")):
        path = f"{DISRUPTIONS}/{registered['disruption_id']}"
        read = ok(client.get(path, headers=staff()), one)
        assert (read["status"], read[field]) == (status, closed_at)
        assert read["line_ids"] == [line_id]
        listed = ok(client.get(DISRUPTIONS, query_string={"status": status}, headers=staff()),
                    DISRUPTIONS)
        assert [item["disruption_id"] for item in listed["items"]] == [
            registered["disruption_id"]
        ]
        assert listed["items"][0] == read


def test_fr_his_01_deactivated_stop_and_line_stay_readable(client, staff, clock):
    stop_ids = new_stops(client, staff(), 2)
    line_id = new_line(client, staff(), stop_ids, minutes=[0, 20])
    published(client, staff, line_id, "2026-12-01", "2026-12-02", ["10:00"])
    ran = [item for day in ("2026-12-01", "2026-12-02") for item in trips_of(client, line_id, day)]
    assert len(ran) == 2
    clock.now = utc("2026-12-03T09:00:00Z")
    stop_id = stop_ids[0]

    ok(client.post(f"{LINES}/{line_id}/deactivation", headers=staff()),
       f"{LINES}/{{line_id}}/deactivation", "post")
    ok(client.post(f"{STOPS}/{stop_id}/deactivation", headers=staff()),
       f"{STOPS}/{{stop_id}}/deactivation", "post")

    line = ok(client.get(f"/api/v1/lines/{line_id}"), "/api/v1/lines/{line_id}")
    stop = ok(client.get(f"/api/v1/stops/{stop_id}"), "/api/v1/stops/{stop_id}")
    assert (line["status"], stop["status"]) == ("deactivated", "deactivated")
    for item in ran:
        assert stop_id in [row["stop_id"] for row in item["stops"]]
        assert trip(client, item["trip_id"]) == item
