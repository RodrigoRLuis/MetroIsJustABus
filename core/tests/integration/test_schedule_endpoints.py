"""Staff schedules, trip generation, reconciliation and recompute against a real, migrated core
database (FR-NET-03..07, FR-OCC-01, NFR-SEC-01, NFR-REL-02, NFR-REL-03, NFR-DAT-03; TD-001 to TD-011
of add-schedules-and-trips)."""

import uuid
from datetime import datetime, timezone
from functools import partial

import pytest

from core.app import create_app
from core.audit.log import AuditLog
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.schedules.service import ScheduleService
from core.trip_window import TripWindow, database_transaction
from testsupport import contracts, core_api
from testsupport.clock import FixedClock
from testsupport.core_api import (
    CORRELATION_ID,
    LINES,
    assert_error,
    count,
    event_schema,
    events,
    new_line,
    new_stops,
    timed,
)
from testsupport.core_seed import insert_disruption

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
SCHEDULES = "/api/v1/admin/schedules"
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
CORE_SCHEMAS = f"{contracts.uri(contracts.CORE_OPENAPI)}#/components/schemas"


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def app(core_db, clock):
    # The app connects with the application role, as in the deployed topology.
    return create_app(database_url=core_db.app_url, clock=clock)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def owner(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


@pytest.fixture
def token(app, clock):
    """Headers with a token of the role, issued at the clock's current instant."""

    def issue(role: str = "staff") -> dict:
        value = app.extensions["core.token_issuer"].issue(uuid.uuid4(), role, clock())
        return {"Authorization": f"Bearer {value}", "X-Correlation-Id": CORRELATION_ID}

    return issue


@pytest.fixture
def staff(token):
    return token("staff")


@pytest.fixture
def passenger(token):
    return token("passenger")


@pytest.fixture
def line(client, staff):
    """Line 15E with stops A, B, C at travel_minutes 0, 40, 75; returns (line_id, [A, B, C])."""
    stop_ids = new_stops(client, staff, 3)
    return new_line(client, staff, stop_ids, minutes=[0, 40, 75]), stop_ids


def schedule_input(line, **changes) -> dict:
    return {
        "line_id": line,
        "name": "Line 15E weekdays",
        "days_of_week": [1, 2, 3, 4, 5],
        "valid_from": "2026-12-07",
        "valid_to": "2026-12-18",
        "priority": 0,
        "trips": [{"departure": "07:15", "capacity": 80}, {"departure": "23:30", "capacity": 40}],
        **changes,
    }


def new_schedule(client, headers, line_id, **changes) -> dict:
    response = client.post(SCHEDULES, json=schedule_input(line_id, **changes), headers=headers)
    assert response.status_code == 201, response.json
    return response.json


def schedule_status(owner, schedule_id) -> str:
    return owner.execute(
        "SELECT status FROM schedules WHERE id = %s", (schedule_id,)
    ).fetchone()[0]


def set_schedule_status(owner, schedule_id, status) -> None:
    owner.execute("UPDATE schedules SET status = %s WHERE id = %s", (status, schedule_id))


# FR-NET-03: create schedules --------------------------------------------------------------------


def test_fr_net_03_staff_create_draft_schedule(client, owner, staff, line):
    line_id, _ = line

    response = client.post(
        SCHEDULES, json=schedule_input(line_id, name="  Line 15E weekdays "), headers=staff
    )

    assert response.status_code == 201
    body = response.json
    assert contracts.validate_response(SCHEDULES, "post", 201, body) == []
    assert contracts.errors(f"{CORE_SCHEMAS}/ScheduleDetail", body) == []
    assert uuid.UUID(body["schedule_id"])
    summary = {key: value for key, value in body.items() if key not in {"schedule_id", "trips"}}
    assert summary == {
        "line_id": line_id,
        "name": "Line 15E weekdays",
        "status": "draft",
        "days_of_week": [1, 2, 3, 4, 5],
        "valid_from": "2026-12-07",
        "valid_to": "2026-12-18",
        "priority": 0,
        "updated_at": "2026-12-07T10:00:00Z",
    }
    assert [(trip["departure"], trip["capacity"]) for trip in body["trips"]] == [
        ("07:15", 80), ("23:30", 40)
    ]
    assert count(owner, "schedule_trips") == 2
    assert count(owner, "trips") == 0
    # Only the events of building the line: a draft writes none.
    assert sorted(event["event_type"] for event in events(owner)) == [
        "core.line.created", "core.stop.created", "core.stop.created", "core.stop.created"
    ]


def test_fr_net_03_duplicate_departures_accepted(client, owner, staff, line):
    line_id, _ = line
    trips = [{"departure": "08:00", "capacity": 80}, {"departure": "08:00", "capacity": 60}]

    body = new_schedule(client, staff, line_id, trips=trips)

    assert [(trip["departure"], trip["capacity"]) for trip in body["trips"]] in (
        [("08:00", 80), ("08:00", 60)], [("08:00", 60), ("08:00", 80)]
    )
    assert len({trip["schedule_trip_id"] for trip in body["trips"]}) == 2
    assert count(owner, "schedule_trips") == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "   "},
        {"trips": []},
        {"trips": [{"departure": "24:00", "capacity": 80}]},
        {"trips": [{"departure": "7:15", "capacity": 80}]},
        {"trips": [{"departure": "07:15", "capacity": 0}]},
        {"trips": [{"departure": "07:15", "capacity": True}]},
        {"trips": [{"departure": "07:15", "capacity": 80, "stop_times": []}]},
        {"days_of_week": [0]},
        {"days_of_week": [1, 1]},
        {"valid_from": "2026-02-30"},
        {"priority": -1},
        {"status": "published"},
        {"line_id": "15E"},
    ],
    ids=["blank-name", "no-trips", "departure-24:00", "departure-7:15", "capacity-0",
         "capacity-bool", "stop-times", "day-0", "day-twice", "invalid-date", "negative-priority",
         "unknown-field", "line-id-not-uuid"],
)
def test_fr_net_05_malformed_schedule_rejected(client, owner, staff, line, changes):
    line_id, _ = line

    response = client.post(SCHEDULES, json=schedule_input(line_id, **changes), headers=staff)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(SCHEDULES, "post", 400, response.json) == []
    assert count(owner, "schedules") == 0


def test_fr_net_04_invalid_schedule_window_rejected(client, owner, staff, line):
    line_id, _ = line
    payload = schedule_input(line_id, valid_from="2026-12-18", valid_to="2026-12-07")

    response = client.post(SCHEDULES, json=payload, headers=staff)

    assert_error(response, 422, "INVALID_SCHEDULE")
    assert contracts.validate_response(SCHEDULES, "post", 422, response.json) == []
    assert count(owner, "schedules") == 0


def test_fr_net_04_schedule_for_a_whole_year_accepted(client, owner, staff, line):
    line_id, _ = line

    body = new_schedule(client, staff, line_id, valid_from="2027-01-01", valid_to="2027-12-31")

    assert (body["status"], body["valid_from"], body["valid_to"]) == (
        "draft", "2027-01-01", "2027-12-31"
    )
    # 366 service days, a leap year's timetable, is the longest window (TD-009).
    new_schedule(client, staff, line_id, valid_from="2027-01-01", valid_to="2028-01-01")
    assert count(owner, "schedules") == 2


def test_fr_net_04_window_over_366_days_rejected(client, owner, staff, line):
    line_id, _ = line
    payload = schedule_input(line_id, valid_from="2027-01-01", valid_to="2028-01-02")

    response = client.post(SCHEDULES, json=payload, headers=staff)

    assert_error(response, 422, "INVALID_SCHEDULE")
    assert contracts.validate_response(SCHEDULES, "post", 422, response.json) == []
    assert count(owner, "schedules") == 0


def test_fr_net_03_unknown_or_deactivated_line_rejected(client, owner, staff, line):
    line_id, _ = line
    unknown = client.post(SCHEDULES, json=schedule_input(str(uuid.uuid4())), headers=staff)
    owner.execute("UPDATE lines SET status = 'deactivated' WHERE id = %s", (line_id,))
    deactivated = client.post(SCHEDULES, json=schedule_input(line_id), headers=staff)

    assert_error(unknown, 404, "LINE_NOT_FOUND")
    assert_error(deactivated, 422, "LINE_NOT_ACTIVE")
    assert contracts.validate_response(SCHEDULES, "post", 422, deactivated.json) == []
    assert count(owner, "schedules") == 0


def test_nfr_sec_01_passenger_or_anonymous_cannot_create_schedule(client, owner, passenger, line):
    line_id, _ = line
    payload = schedule_input(line_id)

    assert_error(client.post(SCHEDULES, json=payload, headers=passenger), 403, "FORBIDDEN")
    assert_error(client.post(SCHEDULES, json=payload), 401, "AUTHENTICATION_REQUIRED")
    assert count(owner, "schedules") == 0


def test_fr_net_03_database_down_create_schedule_unavailable(owner, clock, token, line):
    line_id, _ = line
    client = create_app(database_url=UNREACHABLE, clock=clock).test_client()

    response = client.post(SCHEDULES, json=schedule_input(line_id), headers=token())

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(SCHEDULES, "post", 503, response.json) == []
    assert count(owner, "schedules") == 0
    assert count(owner, "schedule_trips") == 0


# FR-NET-03, FR-NET-04: read and list schedules --------------------------------------------------


def stop_times_of(body, departure) -> list[tuple]:
    [trip] = [trip for trip in body["trips"] if trip["departure"] == departure]
    return [(stop["sequence"], stop["stop_id"], stop["local_time"]) for stop in trip["stop_times"]]


def test_fr_net_03_schedule_detail_shows_computed_stop_times(client, staff, line):
    line_id, (a, b, c) = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]

    response = client.get(f"{SCHEDULES}/{schedule_id}", headers=staff)

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(f"{SCHEDULES}/{{schedule_id}}", "get", 200, body) == []
    assert stop_times_of(body, "07:15") == [(1, a, "07:15"), (2, b, "07:55"), (3, c, "08:30")]
    assert stop_times_of(body, "23:30") == [(1, a, "23:30"), (2, b, "24:10"), (3, c, "24:45")]


def test_fr_net_03_schedule_detail_follows_line_edit(client, staff, line, clock):
    line_id, (a, b, c) = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    clock.advance(60)

    edit = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed([a, b, c], [0, 45, 75])}, headers=staff
    )
    assert edit.status_code == 200

    body = client.get(f"{SCHEDULES}/{schedule_id}", headers=staff).json
    assert stop_times_of(body, "07:15") == [(1, a, "07:15"), (2, b, "08:00"), (3, c, "08:30")]
    # The schedule itself did not change.
    assert body["updated_at"] == "2026-12-07T10:00:00Z"


def test_fr_net_04_staff_list_schedules_of_line(client, owner, staff, line):
    line_id, stop_ids = line
    draft = new_schedule(client, staff, line_id, name="Draft")["schedule_id"]
    published = new_schedule(client, staff, line_id, name="Published")["schedule_id"]
    withdrawn = new_schedule(client, staff, line_id, name="Withdrawn")["schedule_id"]
    set_schedule_status(owner, published, "published")
    set_schedule_status(owner, withdrawn, "withdrawn")
    other_line = new_line(client, staff, stop_ids, code="728")
    other = new_schedule(client, staff, other_line, name="Other")["schedule_id"]

    response = client.get(SCHEDULES, query_string={"line_id": line_id}, headers=staff)

    assert response.status_code == 200
    assert contracts.validate_response(SCHEDULES, "get", 200, response.json) == []
    found = {item["schedule_id"]: item["status"] for item in response.json["items"]}
    assert found == {draft: "draft", published: "published", withdrawn: "withdrawn"}
    everything = client.get(SCHEDULES, headers=staff).json["items"]
    assert {item["schedule_id"] for item in everything} == {draft, published, withdrawn, other}
    assert_error(
        client.get(SCHEDULES, query_string={"line_id": "15E"}, headers=staff),
        400, "VALIDATION_ERROR",
    )


def test_fr_net_04_unknown_schedule_not_found(client, staff):
    response = client.get(f"{SCHEDULES}/{uuid.uuid4()}", headers=staff)

    assert_error(response, 404, "SCHEDULE_NOT_FOUND")
    assert contracts.validate_response(
        f"{SCHEDULES}/{{schedule_id}}", "get", 404, response.json
    ) == []
    assert_error(client.get(f"{SCHEDULES}/not-a-uuid", headers=staff), 400, "VALIDATION_ERROR")


def test_nfr_sec_01_passenger_or_anonymous_cannot_read_schedules(client, staff, passenger, line):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]

    for path in (SCHEDULES, f"{SCHEDULES}/{schedule_id}"):
        assert_error(client.get(path, headers=passenger), 403, "FORBIDDEN")
        assert_error(client.get(path), 401, "AUTHENTICATION_REQUIRED")


# FR-NET-03, FR-NET-04, FR-NET-05, FR-NET-06: publish schedules ----------------------------------

TRIPS = "/api/v1/trips"
TRIP_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "trip-v1.schema.json")


def publish(client, headers, schedule_id):
    return client.post(f"{SCHEDULES}/{schedule_id}/publication", headers=headers)


def withdraw(client, headers, schedule_id):
    return client.post(f"{SCHEDULES}/{schedule_id}/withdrawal", headers=headers)


def published(client, headers, line_id, **changes) -> str:
    schedule_id = new_schedule(client, headers, line_id, **changes)["schedule_id"]
    response = publish(client, headers, schedule_id)
    assert response.status_code == 200, response.json
    return schedule_id


def trips(owner, schedule_id=None, status=None) -> list[tuple]:
    """(service_day, departure "HH:MM", status, trip_id) of the trips, ordered."""
    clauses, params = [], []
    if schedule_id:
        clauses.append("trips.schedule_id = %s")
        params.append(schedule_id)
    if status:
        clauses.append("trips.status = %s")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = owner.execute(
        "SELECT trips.service_day, schedule_trips.departure_minutes, trips.status, trips.id"
        " FROM trips JOIN schedule_trips ON schedule_trips.id = trips.schedule_trip_id"
        f"{where} ORDER BY 1, 2, 4",
        params,
    ).fetchall()
    return [
        (day.isoformat(), f"{minutes // 60:02d}:{minutes % 60:02d}", status, str(trip_id))
        for day, minutes, status, trip_id in rows
    ]


def trip_events(owner) -> list[dict]:
    return [event for event in events(owner) if event["event_type"].startswith("core.trip.")]


def schedule_events(owner) -> list[dict]:
    return [event for event in events(owner) if event["event_type"].startswith("core.schedule.")]


def scheduled_at(client, trip_id) -> list[str]:
    return [stop["scheduled_at"] for stop in client.get(f"{TRIPS}/{trip_id}").json["stops"]]


# The weekdays of the rolling window at NOW, which runs from Monday 2026-12-07 to Sunday 2026-12-13
# (TD-001 of add-rolling-trip-generation); 2026-12-14 to 2026-12-18 lie after it.
WEEKDAYS_FROM_DEC_7 = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


def test_fr_net_03_publish_generates_trips_of_window(client, owner, staff, line):
    line_id, (a, b, c) = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]

    response = publish(client, staff, schedule_id)

    assert response.status_code == 200
    body = response.json
    path = f"{SCHEDULES}/{{schedule_id}}/publication"
    assert contracts.validate_response(path, "post", 200, body) == []
    assert (body["status"], body["updated_at"]) == ("published", "2026-12-07T10:00:00Z")
    generated = [(day, departure) for day, departure, _, _ in trips(owner)]
    # Today's 07:15 run departed before 10:00Z, so it is not generated.
    assert generated == sorted(
        [(day, "23:30") for day in WEEKDAYS_FROM_DEC_7]
        + [(day, "07:15") for day in WEEKDAYS_FROM_DEC_7[1:]]
    )
    assert len(generated) == 9
    assert max(day for day, _ in generated) <= "2026-12-13"
    [schedule_event] = schedule_events(owner)
    assert schedule_event["event_type"] == "core.schedule.published"
    assert schedule_event["event_version"] == 2
    assert schedule_event["data"] == body
    assert contracts.errors(event_schema("core.schedule.published"), schedule_event) == []
    trip_published = trip_events(owner)
    assert len(trip_published) == 9
    for event in [schedule_event, *trip_published]:
        assert event["correlation_id"] == CORRELATION_ID
        assert event["occurred_at"] == "2026-12-07T10:00:00Z"
    for event in trip_published:
        assert event["event_type"] == "core.trip.scheduled"
        assert contracts.errors(event_schema("core.trip.scheduled"), event) == []
        # The event carries exactly what the trip endpoint shows.
        assert client.get(f"{TRIPS}/{event['data']['trip_id']}").json == event["data"]

    [late] = [trip for trip in trips(owner) if trip[:2] == ("2026-12-11", "23:30")]
    trip = client.get(f"{TRIPS}/{late[3]}").json
    assert contracts.errors(TRIP_SCHEMA, trip) == []
    assert (trip["schedule_id"], trip["line_id"], trip["capacity"]) == (schedule_id, line_id, 40)
    assert [(s["stop_id"], s["local_time"], s["scheduled_at"]) for s in trip["stops"]] == [
        (a, "23:30", "2026-12-11T23:30:00Z"),
        (b, "24:10", "2026-12-12T00:10:00Z"),
        (c, "24:45", "2026-12-12T00:45:00Z"),
    ]
    assert all(s["expected_at"] == s["scheduled_at"] for s in trip["stops"])


def test_fr_net_04_publish_skips_days_before_today(client, owner, staff, line):
    line_id, _ = line

    published(client, staff, line_id, valid_from="2026-12-01", valid_to="2026-12-18")

    days = {day for day, _, _, _ in trips(owner)}
    assert (min(days), max(days)) == ("2026-12-07", "2026-12-11")
    assert len(trips(owner)) == 9


def test_fr_net_04_publish_window_in_past_rejected(client, owner, staff, line):
    line_id, _ = line
    schedule_id = new_schedule(
        client, staff, line_id, valid_from="2026-11-30", valid_to="2026-12-06"
    )["schedule_id"]

    response = publish(client, staff, schedule_id)

    assert_error(response, 422, "INVALID_SCHEDULE")
    path = f"{SCHEDULES}/{{schedule_id}}/publication"
    assert contracts.validate_response(path, "post", 422, response.json) == []
    assert schedule_status(owner, schedule_id) == "draft"
    assert trips(owner) == [] and schedule_events(owner) == []


def test_fr_net_03_dst_trips_generated_when_window_reaches_them(
    client, core_db, owner, token, clock
):
    # Monday 2027-03-22: the window runs to Sunday 2027-03-28, the night clocks go forward.
    clock.now = datetime(2027, 3, 22, 10, 0, tzinfo=timezone.utc)
    staff = token()
    stop_ids = new_stops(client, staff, 3)
    line_id = new_line(client, staff, stop_ids, minutes=[0, 45, 120])

    published(
        client, staff, line_id, days_of_week=[7], valid_from="2027-03-21",
        valid_to="2027-04-04", trips=[{"departure": "00:30", "capacity": 80}],
    )
    assert [day for day, _, _, _ in trips(owner)] == ["2027-03-28"]

    # A week later the rolling generation reaches the following Sunday (TD-002 of
    # add-rolling-trip-generation).
    clock.now = datetime(2027, 3, 29, 10, 0, tzinfo=timezone.utc)
    task = TripWindow(partial(database_transaction, core_db.app_url), clock)
    while task.run_once(clock()):
        pass

    by_day = {day: trip_id for day, _, _, trip_id in trips(owner)}
    assert sorted(by_day) == ["2027-03-28", "2027-04-04"]
    assert scheduled_at(client, by_day["2027-03-28"]) == [
        "2027-03-28T00:30:00Z", "2027-03-28T01:00:00Z", "2027-03-28T01:30:00Z"
    ]
    assert scheduled_at(client, by_day["2027-04-04"]) == [
        "2027-04-03T23:30:00Z", "2027-04-04T00:15:00Z", "2027-04-04T01:30:00Z"
    ]


def test_fr_net_04_repeated_publication_writes_nothing(client, owner, staff, line, clock):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    first = publish(client, staff, schedule_id).json
    before = (trips(owner), events(owner))
    clock.advance(60)

    again = publish(client, staff, schedule_id)

    assert again.status_code == 200
    assert again.json == first
    assert (trips(owner), events(owner)) == before


def test_fr_net_04_publish_withdrawn_schedule_rejected(client, owner, staff, line):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    assert withdraw(client, staff, schedule_id).status_code == 200

    response = publish(client, staff, schedule_id)

    assert_error(response, 422, "SCHEDULE_STATE_INVALID")
    assert schedule_status(owner, schedule_id) == "withdrawn"
    assert trips(owner) == [] and schedule_events(owner) == []


def test_fr_net_04_publish_on_deactivated_line_rejected(client, owner, staff, line):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    deactivation = client.post(f"{LINES}/{line_id}/deactivation", headers=staff)
    assert deactivation.status_code == 200

    response = publish(client, staff, schedule_id)

    assert_error(response, 422, "LINE_NOT_ACTIVE")
    assert schedule_status(owner, schedule_id) == "draft"
    assert trips(owner) == [] and schedule_events(owner) == []


def test_fr_net_04_repeated_publication_on_deactivated_line_answers_200(
    client, owner, token, staff, line, clock
):
    line_id, _ = line
    schedule_id = new_schedule(
        client, staff, line_id, days_of_week=[1], valid_from="2026-12-07", valid_to="2026-12-07",
        trips=[{"departure": "12:00", "capacity": 80}],
    )["schedule_id"]
    first = publish(client, staff, schedule_id).json
    # A line can be deactivated once its last trip has run (TD-003 of add-network-management).
    clock.now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    later = token("staff")
    deactivation = client.post(f"{LINES}/{line_id}/deactivation", headers=later)
    assert deactivation.status_code == 200, deactivation.json
    before = (trips(owner), events(owner))

    # A retry of a publication that succeeded is answered by the lifecycle table (TD-006).
    again = publish(client, later, schedule_id)

    assert again.status_code == 200
    assert again.json == first
    assert (trips(owner), events(owner)) == before


def test_fr_net_05_same_priority_shared_day_conflict(client, owner, staff, line):
    line_id, _ = line
    published(client, staff, line_id)
    before = (trips(owner), events(owner))
    friday = new_schedule(
        client, staff, line_id, days_of_week=[5], valid_from="2026-12-18", valid_to="2026-12-18",
        trips=[{"departure": "12:00", "capacity": 80}],
    )["schedule_id"]

    response = publish(client, staff, friday)

    assert_error(response, 409, "SCHEDULE_CONFLICT")
    path = f"{SCHEDULES}/{{schedule_id}}/publication"
    assert contracts.validate_response(path, "post", 409, response.json) == []
    assert schedule_status(owner, friday) == "draft"
    assert (trips(owner), events(owner)) == before


def test_nfr_rel_02_outbox_failure_publish_leaves_draft(client, owner, staff, line):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    events_before = events(owner)
    # The outbox insert now fails inside the publication's transaction.
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = publish(client, staff, schedule_id)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert schedule_status(owner, schedule_id) == "draft"
    assert trips(owner) == [] and count(owner, "trip_stop_times") == 0
    assert events(owner) == events_before


def test_nfr_rel_02_broker_down_publish_succeeds(client, owner, staff, line, monkeypatch):
    # Core's request path never touches the broker: the relay (FEAT-CORE-07) publishes later.
    monkeypatch.setenv("RABBITMQ_URL", "amqp://metro:unused@127.0.0.1:1/")
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]

    response = publish(client, staff, schedule_id)

    assert response.status_code == 200
    waiting = owner.execute(
        "SELECT count(*) FROM outbox_events WHERE published_at IS NULL"
        " AND (event_type = 'core.schedule.published' OR event_type = 'core.trip.scheduled')"
    ).fetchone()[0]
    assert waiting == 10


def test_nfr_sec_01_passenger_or_anonymous_cannot_publish_schedule(
    client, owner, staff, passenger, line
):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]

    assert_error(publish(client, passenger, schedule_id), 403, "FORBIDDEN")
    assert_error(publish(client, {}, schedule_id), 401, "AUTHENTICATION_REQUIRED")
    assert schedule_status(owner, schedule_id) == "draft"
    assert trips(owner) == []


# FR-NET-04, FR-NET-07: withdraw schedules and stacked priorities ---------------------------------


def trip_row(owner, trip_id) -> tuple:
    return owner.execute(
        "SELECT status, capacity, updated_at FROM trips WHERE id = %s", (trip_id,)
    ).fetchone()


def stored_stops(owner, trip_id) -> list[tuple]:
    return owner.execute(
        "SELECT sequence, stop_id::text, local_minutes, scheduled_at, expected_at"
        " FROM trip_stop_times WHERE trip_id = %s ORDER BY sequence",
        (trip_id,),
    ).fetchall()


def event_types(event_list) -> list[str]:
    return sorted(event["event_type"] for event in event_list)


def new_events(owner, before) -> list[dict]:
    known = {event["event_id"] for event in before}
    return [event for event in events(owner) if event["event_id"] not in known]


def test_fr_net_04_withdraw_published_keeps_started_and_past_trips(
    client, owner, staff, token, line, clock
):
    line_id, _ = line
    schedule_id = published(client, staff, line_id)
    # 2026-12-09T07:30Z: everything up to 2026-12-08 ran, today's 07:15 run is between stops.
    clock.now = datetime(2026, 12, 9, 7, 30, tzinfo=timezone.utc)
    ran = [trip for trip in trips(owner) if trip[0] < "2026-12-09" or trip[:2] == (
        "2026-12-09", "07:15")]
    to_come = [trip for trip in trips(owner) if trip not in ran]
    kept = {trip[3]: (trip_row(owner, trip[3]), stored_stops(owner, trip[3])) for trip in ran}
    before = events(owner)

    response = withdraw(client, token(), schedule_id)

    assert response.status_code == 200
    body = response.json
    path = f"{SCHEDULES}/{{schedule_id}}/withdrawal"
    assert contracts.validate_response(path, "post", 200, body) == []
    assert (body["status"], body["updated_at"]) == ("withdrawn", "2026-12-09T07:30:00Z")
    # The window at publication ended on 2026-12-13, so the trips to come are those of 2026-12-09
    # to 2026-12-11.
    assert len(ran) == 4 and len(to_come) == 5
    assert {trip[3] for trip in trips(owner, status="withdrawn")} == {trip[3] for trip in to_come}
    assert {
        trip_id: (trip_row(owner, trip_id), stored_stops(owner, trip_id)) for trip_id in kept
    } == kept
    written = new_events(owner, before)
    assert event_types(written) == ["core.schedule.withdrawn"] + ["core.trip.withdrawn"] * 5
    assert written[0]["event_version"] == 2
    for event in written:
        assert contracts.errors(event_schema(event["event_type"]), event) == []
        assert event["correlation_id"] == CORRELATION_ID
    withdrawn_trips = [e["data"] for e in written if e["event_type"] == "core.trip.withdrawn"]
    assert {data["status"] for data in withdrawn_trips} == {"withdrawn"}
    assert {data["updated_at"] for data in withdrawn_trips} == {"2026-12-09T07:30:00Z"}


def test_fr_net_04_withdraw_draft_discards_without_event(client, owner, staff, line, clock):
    line_id, _ = line
    schedule_id = new_schedule(client, staff, line_id)["schedule_id"]
    before = events(owner)
    clock.advance(60)

    response = withdraw(client, staff, schedule_id)

    assert response.status_code == 200
    assert (response.json["status"], response.json["updated_at"]) == (
        "withdrawn", "2026-12-07T10:01:00Z"
    )
    assert events(owner) == before
    assert trips(owner) == []
    # The discarded draft is kept and can still be read.
    assert client.get(f"{SCHEDULES}/{schedule_id}", headers=staff).json["status"] == "withdrawn"


def test_fr_net_04_repeated_withdrawal_writes_nothing(client, owner, staff, line, clock):
    line_id, _ = line
    schedule_id = published(client, staff, line_id)
    first = withdraw(client, staff, schedule_id).json
    before = (trips(owner), events(owner))
    clock.advance(60)

    again = withdraw(client, staff, schedule_id)

    assert again.status_code == 200
    assert again.json == first
    assert (trips(owner), events(owner)) == before


def test_fr_net_04_withdraw_unknown_schedule_not_found(client, staff):
    response = withdraw(client, staff, uuid.uuid4())

    assert_error(response, 404, "SCHEDULE_NOT_FOUND")
    path = f"{SCHEDULES}/{{schedule_id}}/withdrawal"
    assert contracts.validate_response(path, "post", 404, response.json) == []


CHRISTMAS_EVE = "2026-12-24"
# Monday of Christmas week, 10:00Z: the rolling window runs from 2026-12-21 to 2026-12-27, so it
# holds Christmas Eve (TD-001 of add-rolling-trip-generation).
CHRISTMAS_WEEK = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
BASE = {"valid_from": "2026-12-21", "valid_to": "2026-12-31"}
OVERRIDE = {"days_of_week": [4], "valid_from": CHRISTMAS_EVE, "valid_to": CHRISTMAS_EVE}


def on_day(owner, schedule_id, day=CHRISTMAS_EVE) -> list[tuple]:
    return [trip for trip in trips(owner, schedule_id) if trip[0] == day]


def test_fr_net_04_holiday_override_withdraws_base_trips_of_day(client, owner, token, line, clock):
    line_id, _ = line
    clock.now = CHRISTMAS_WEEK
    staff = token()
    base = published(client, staff, line_id, **BASE)
    base_before = trips(owner, base)
    before = events(owner)

    holiday = published(
        client, staff, line_id, priority=1, trips=[{"departure": "09:00", "capacity": 60}],
        **OVERRIDE,
    )

    christmas_eve = on_day(owner, base)
    assert [status for _, _, status, _ in christmas_eve] == ["withdrawn", "withdrawn"]
    assert {trip[3] for trip in christmas_eve} == {
        trip[3] for trip in base_before if trip[0] == CHRISTMAS_EVE
    }
    other_days = [trip for trip in trips(owner, base) if trip[0] != CHRISTMAS_EVE]
    assert other_days == [trip for trip in base_before if trip[0] != CHRISTMAS_EVE]
    assert [(departure, status) for _, departure, status, _ in on_day(owner, holiday)] == [
        ("09:00", "scheduled")
    ]
    assert event_types(new_events(owner, before)) == [
        "core.schedule.published", "core.trip.scheduled", "core.trip.withdrawn",
        "core.trip.withdrawn",
    ]


def test_fr_net_04_stacked_overrides_reinstate_next_priority(client, owner, token, line, clock):
    line_id, _ = line
    clock.now = CHRISTMAS_WEEK
    staff = token()
    base = published(client, staff, line_id, **BASE)
    holiday = published(
        client, staff, line_id, priority=1,
        trips=[{"departure": "09:00", "capacity": 60}, {"departure": "18:00", "capacity": 60}],
        **OVERRIDE,
    )
    holiday_trips = on_day(owner, holiday)
    special = published(
        client, staff, line_id, priority=2, trips=[{"departure": "20:00", "capacity": 90}],
        **OVERRIDE,
    )
    assert [status for _, _, status, _ in on_day(owner, holiday)] == ["withdrawn", "withdrawn"]
    assert [status for _, _, status, _ in on_day(owner, base)] == ["withdrawn", "withdrawn"]
    before = events(owner)

    response = withdraw(client, staff, special)

    assert response.status_code == 200
    # Scheduled again, with the same trip ids.
    assert on_day(owner, holiday) == holiday_trips
    assert [status for _, _, status, _ in on_day(owner, base)] == ["withdrawn", "withdrawn"]
    assert [status for _, _, status, _ in on_day(owner, special)] == ["withdrawn"]
    written = new_events(owner, before)
    assert event_types(written) == [
        "core.schedule.withdrawn", "core.trip.reinstated", "core.trip.reinstated",
        "core.trip.withdrawn",
    ]
    for event in written:
        assert contracts.errors(event_schema(event["event_type"]), event) == []
    reinstated = [e["data"] for e in written if e["event_type"] == "core.trip.reinstated"]
    assert {data["trip_id"] for data in reinstated} == {trip[3] for trip in holiday_trips}
    assert {(data["status"], data["capacity"]) for data in reinstated} == {("scheduled", 60)}


def test_fr_net_04_override_keeps_started_base_trip(client, owner, token, line, clock):
    line_id, _ = line
    clock.now = CHRISTMAS_WEEK
    base = published(
        client, token(), line_id,
        trips=[{"departure": "07:15", "capacity": 80}, {"departure": "11:30", "capacity": 80},
               {"departure": "23:30", "capacity": 40}],
        **BASE,
    )
    # 12:00Z on 2026-12-24: the 07:15 run ended, the 11:30 run is between stops (last at 12:45).
    clock.now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)

    response = publish(
        client, token(),
        new_schedule(client, token(), line_id, priority=1,
                     trips=[{"departure": "09:00", "capacity": 60},
                            {"departure": "14:00", "capacity": 60}],
                     **OVERRIDE)["schedule_id"],
    )

    assert response.status_code == 200
    assert [(departure, status) for _, departure, status, _ in on_day(owner, base)] == [
        ("07:15", "scheduled"), ("11:30", "scheduled"), ("23:30", "withdrawn")
    ]
    # The override's 09:00 run would have departed already, so it is not generated.
    holiday = response.json["schedule_id"]
    assert [(departure, status) for _, departure, status, _ in on_day(owner, holiday)] == [
        ("14:00", "scheduled")
    ]


def test_fr_net_07_reinstated_trip_follows_current_line(client, owner, token, line, clock):
    line_id, (a, b, c) = line
    clock.now = CHRISTMAS_WEEK
    staff = token()
    base = published(client, staff, line_id, **BASE)
    [early, late] = on_day(owner, base)
    holiday = published(
        client, staff, line_id, priority=1, trips=[{"departure": "09:00", "capacity": 60}],
        **OVERRIDE,
    )
    owner.execute("UPDATE trips SET capacity = 75 WHERE id = %s", (late[3],))
    [d] = new_stops(client, staff, 1)
    clock.advance(60)
    edit = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed([a, d, b, c], [0, 20, 45, 80])}, headers=staff
    )
    assert edit.status_code == 200
    clock.advance(60)

    response = withdraw(client, staff, holiday)

    assert response.status_code == 200
    assert [(trip[3], trip[2]) for trip in on_day(owner, base)] == [
        (early[3], "scheduled"), (late[3], "scheduled")
    ]
    trip = client.get(f"{TRIPS}/{late[3]}").json
    assert (trip["capacity"], trip["updated_at"]) == (75, "2026-12-21T10:02:00Z")
    assert [(s["stop_id"], s["local_time"], s["scheduled_at"]) for s in trip["stops"]] == [
        (a, "23:30", "2026-12-24T23:30:00Z"),
        (d, "23:50", "2026-12-24T23:50:00Z"),
        (b, "24:15", "2026-12-25T00:15:00Z"),
        (c, "24:50", "2026-12-25T00:50:00Z"),
    ]


def test_nfr_sec_01_passenger_or_anonymous_cannot_withdraw_schedule(
    client, owner, staff, passenger, line
):
    line_id, _ = line
    schedule_id = published(client, staff, line_id)
    before = trips(owner)

    assert_error(withdraw(client, passenger, schedule_id), 403, "FORBIDDEN")
    assert_error(withdraw(client, {}, schedule_id), 401, "AUTHENTICATION_REQUIRED")
    assert schedule_status(owner, schedule_id) == "published"
    assert trips(owner) == before


# NFR-REL-03, TD-007: concurrent publications ------------------------------------------------------


def schedule_service(connection, clock) -> ScheduleService:
    repository, outbox = ScheduleRepository(connection), Outbox(connection)
    audit = AuditLog(connection, core_api.TEST_ACTOR)
    return ScheduleService(
        repository, TripPlanner(repository, outbox), clock, outbox, audit=audit
    )


@pytest.mark.parametrize("first", ["base-first", "override-first"])
def test_fr_net_04_concurrent_stacked_publications_one_winner_per_day(
    client, core_db, owner, token, line, clock, first
):
    line_id, _ = line
    clock.now = CHRISTMAS_WEEK
    staff = token()
    base = uuid.UUID(new_schedule(client, staff, line_id, **BASE)["schedule_id"])
    holiday = uuid.UUID(new_schedule(
        client, staff, line_id, priority=1, trips=[{"departure": "09:00", "capacity": 60}],
        **OVERRIDE,
    )["schedule_id"])
    order = [base, holiday] if first == "base-first" else [holiday, base]

    outcomes = core_api.race(
        core_db, owner, lambda connection: schedule_service(connection, clock),
        lambda service: service.publish(order[0], CORRELATION_ID),
        lambda service: service.publish(order[1], CORRELATION_ID),
    )

    assert outcomes == ("ok", "ok")
    assert schedule_status(owner, base) == schedule_status(owner, holiday) == "published"
    scheduled = {(day, str(trip_schedule)) for day, trip_schedule in owner.execute(
        "SELECT service_day::text, schedule_id FROM trips WHERE status = 'scheduled'"
    ).fetchall()}
    assert {schedule for day, schedule in scheduled if day == CHRISTMAS_EVE} == {str(holiday)}
    # The window ends on Sunday 2026-12-27: the base schedule's later days have no trips yet.
    assert {day for day, schedule in scheduled if schedule == str(base)} == {
        "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-25",
    }


# FR-NET-07: line edits recompute the trips that have not started ---------------------------------


def edit_line(client, headers, line_id, stop_ids, minutes):
    response = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed(stop_ids, minutes)}, headers=headers
    )
    assert response.status_code == 200, response.json
    return response


def trip_stops(client, trip_id) -> list[tuple]:
    return [
        (stop["stop_id"], stop["local_time"], stop["scheduled_at"])
        for stop in client.get(f"{TRIPS}/{trip_id}").json["stops"]
    ]


@pytest.fixture
def todays_runs(client, owner, token, line, clock):
    """At 09:00Z, a schedule for today (Monday 2026-12-07) with runs at 09:30 and 23:30; the clock
    then stands at 10:00Z, when the 09:30 run is between stops. Returns {departure: trip_id}."""
    line_id, _ = line
    clock.now = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    published(
        client, token(), line_id, valid_from="2026-12-07", valid_to="2026-12-07",
        trips=[{"departure": "09:30", "capacity": 80}, {"departure": "23:30", "capacity": 40}],
    )
    clock.now = NOW
    return {departure: trip_id for _, departure, _, trip_id in trips(owner)}


def test_fr_net_07_line_edit_recomputes_unstarted_trips(client, owner, token, line, todays_runs):
    line_id, (a, b, c) = line
    [d] = new_stops(client, token(), 1)
    running = todays_runs["09:30"]
    running_before = (trip_row(owner, running), stored_stops(owner, running))
    late_before = trip_row(owner, todays_runs["23:30"])

    edit_line(client, token(), line_id, [a, d, b, c], [0, 20, 45, 80])

    assert trip_stops(client, todays_runs["23:30"]) == [
        (a, "23:30", "2026-12-07T23:30:00Z"),
        (d, "23:50", "2026-12-07T23:50:00Z"),
        (b, "24:15", "2026-12-08T00:15:00Z"),
        (c, "24:50", "2026-12-08T00:50:00Z"),
    ]
    status, capacity, updated_at = trip_row(owner, todays_runs["23:30"])
    assert (status, capacity) == late_before[:2] == ("scheduled", 40)
    assert updated_at == NOW
    assert (trip_row(owner, running), stored_stops(owner, running)) == running_before
    assert [stop[0] for stop in trip_stops(client, running)] == [a, b, c]


def test_fr_net_07_recompute_keeps_overridden_capacity(client, owner, token, line, todays_runs):
    line_id, (a, b, c) = line
    capacity = client.put(
        f"/api/v1/admin/trips/{todays_runs['23:30']}/capacity", json={"capacity": 100},
        headers=token(),
    )
    assert capacity.status_code == 200

    edit_line(client, token(), line_id, [a, b, c], [0, 45, 75])

    trip = client.get(f"{TRIPS}/{todays_runs['23:30']}").json
    assert trip["capacity"] == 100
    assert trip["stops"][1]["local_time"] == "24:15"


def test_fr_net_07_line_edit_one_line_event_and_trip_scheduled_per_trip(
    client, owner, staff, line, clock
):
    line_id, (a, b, c) = line
    published(
        client, staff, line_id, valid_from="2026-12-08", valid_to="2026-12-10",
        trips=[{"departure": departure, "capacity": 80}
               for departure in ("07:15", "12:00", "18:00", "23:30")],
    )
    before_trips = {trip_id: trip_row(owner, trip_id) for *_, trip_id in trips(owner)}
    assert len(before_trips) == 12
    before = events(owner)
    clock.advance(60)

    response = edit_line(client, staff, line_id, [a, b, c], [0, 45, 75])

    written = new_events(owner, before)
    assert event_types(written) == ["core.line.updated"] + ["core.trip.scheduled"] * 12
    for event in written:
        assert contracts.errors(event_schema(event["event_type"]), event) == []
        assert event["correlation_id"] == CORRELATION_ID
        assert event["occurred_at"] == "2026-12-07T10:01:00Z"
    [line_event] = [e for e in written if e["event_type"] == "core.line.updated"]
    assert line_event["data"] == response.json
    recomputed = [e["data"] for e in written if e["event_type"] == "core.trip.scheduled"]
    assert {data["trip_id"] for data in recomputed} == {str(trip_id) for trip_id in before_trips}
    assert {data["updated_at"] for data in recomputed} == {"2026-12-07T10:01:00Z"}
    for data in recomputed:
        assert data == client.get(f"{TRIPS}/{data['trip_id']}").json
        assert data["stops"][1]["local_time"] == local_plus(data["stops"][0]["local_time"], 45)


def local_plus(local_time: str, minutes: int) -> str:
    hours, mins = (int(part) for part in local_time.split(":"))
    total = hours * 60 + mins + minutes
    return f"{total // 60:02d}:{total % 60:02d}"


def test_nfr_dat_03_recompute_across_spring_forward(client, owner, token, clock):
    # Published on the morning of the day, so the day lies in the rolling window.
    clock.now = datetime(2027, 3, 27, 10, 0, tzinfo=timezone.utc)
    stop_ids = new_stops(client, token(), 3)
    line_id = new_line(client, token(), stop_ids, minutes=[0, 45, 120])
    published(
        client, token(), line_id, days_of_week=[6], valid_from="2027-03-27",
        valid_to="2027-03-27", trips=[{"departure": "23:30", "capacity": 80}],
    )
    [(_, _, _, trip_id)] = trips(owner)
    clock.now = datetime(2027, 3, 27, 22, 0, tzinfo=timezone.utc)

    edit_line(client, token(), line_id, stop_ids, [0, 20, 90])

    assert [(local, at) for _, local, at in trip_stops(client, trip_id)] == [
        ("23:30", "2027-03-27T23:30:00Z"),
        ("23:50", "2027-03-27T23:50:00Z"),
        # 01:00 does not exist in Lisbon that night: the clocks jump to 02:00 at 01:00Z.
        ("25:00", "2027-03-28T01:00:00Z"),
    ]


def test_fr_net_07_delayed_first_stop_counts_as_not_started(
    client, owner, token, line, todays_runs
):
    line_id, (a, b, c) = line
    # The 09:30 run still waits at its first stop at 10:00Z: expected there at 10:15Z.
    owner.execute(
        "UPDATE trip_stop_times SET expected_at = '2026-12-07T10:15:00Z'"
        " WHERE trip_id = %s AND sequence = 1",
        (todays_runs["09:30"],),
    )

    edit_line(client, token(), line_id, [a, b, c], [0, 45, 75])

    assert trip_stops(client, todays_runs["09:30"])[1] == (b, "10:15", "2026-12-07T10:15:00Z")
    assert trip_row(owner, todays_runs["09:30"])[2] == NOW


def test_fr_net_07_withdrawn_and_cancelled_trips_not_recomputed(
    client, owner, token, line, todays_runs
):
    line_id, (a, b, c) = line
    owner.execute("UPDATE trips SET status = 'withdrawn' WHERE id = %s", (todays_runs["23:30"],))
    owner.execute("UPDATE trips SET status = 'cancelled' WHERE id = %s", (todays_runs["09:30"],))
    owner.execute(
        "UPDATE trip_stop_times SET expected_at = scheduled_at + interval '1 hour'"
        " WHERE trip_id = %s", (todays_runs["09:30"],)
    )
    before = {trip_id: (trip_row(owner, trip_id), stored_stops(owner, trip_id))
              for trip_id in todays_runs.values()}
    events_before = events(owner)

    edit_line(client, token(), line_id, [a, b, c], [0, 45, 75])

    after = {trip_id: (trip_row(owner, trip_id), stored_stops(owner, trip_id))
             for trip_id in todays_runs.values()}
    assert after == before
    assert event_types(new_events(owner, events_before)) == ["core.line.updated"]


def test_nfr_rel_02_recompute_failure_rolls_back_line_and_trips(
    client, owner, token, line, todays_runs
):
    line_id, (a, b, c) = line
    line_before = owner.execute(
        "SELECT updated_at FROM lines WHERE id = %s", (line_id,)
    ).fetchone()
    stops_before = owner.execute(
        "SELECT * FROM line_stops WHERE line_id = %s ORDER BY sequence", (line_id,)
    ).fetchall()
    trips_before = {trip_id: (trip_row(owner, trip_id), stored_stops(owner, trip_id))
                    for trip_id in todays_runs.values()}
    events_before = events(owner)
    # Writing the recomputed trip's event now fails inside the line edit's transaction.
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed([a, b, c], [0, 45, 75])}, headers=token()
    )

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert owner.execute(
        "SELECT updated_at FROM lines WHERE id = %s", (line_id,)
    ).fetchone() == line_before
    assert owner.execute(
        "SELECT * FROM line_stops WHERE line_id = %s ORDER BY sequence", (line_id,)
    ).fetchall() == stops_before
    assert {trip_id: (trip_row(owner, trip_id), stored_stops(owner, trip_id))
            for trip_id in todays_runs.values()} == trips_before
    assert events(owner) == events_before


# FR-OCC-01: trip capacity override ---------------------------------------------------------------

CAPACITY = "/api/v1/admin/trips/{trip_id}/capacity"


def override(client, headers, trip_id, payload):
    return client.put(CAPACITY.format(trip_id=trip_id), json=payload, headers=headers)


def template_capacities(owner) -> list:
    return owner.execute("SELECT id, capacity FROM schedule_trips ORDER BY id").fetchall()


def test_fr_occ_01_staff_override_trip_capacity(client, owner, staff, line, clock):
    line_id, _ = line
    published(client, staff, line_id)
    target = [trip for trip in trips(owner) if trip[:2] == ("2026-12-08", "07:15")][0][3]
    others = {trip[3]: trip_row(owner, trip[3]) for trip in trips(owner) if trip[3] != target}
    templates = template_capacities(owner)
    before = events(owner)
    clock.advance(60)

    response = override(client, staff, target, {"capacity": 100})

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(CAPACITY, "put", 200, body) == []
    assert (body["trip_id"], body["capacity"], body["updated_at"]) == (
        target, 100, "2026-12-07T10:01:00Z"
    )
    assert body == client.get(f"{TRIPS}/{target}").json
    [event] = new_events(owner, before)
    assert event["event_type"] == "core.trip.updated"
    assert event["data"] == body
    assert (event["correlation_id"], event["occurred_at"]) == (
        CORRELATION_ID, "2026-12-07T10:01:00Z"
    )
    assert contracts.errors(event_schema("core.trip.updated"), event) == []
    assert template_capacities(owner) == templates
    assert {trip_id: trip_row(owner, trip_id) for trip_id in others} == others


def test_fr_occ_01_same_capacity_writes_no_event(client, owner, staff, line, clock):
    line_id, _ = line
    published(client, staff, line_id)
    target = trips(owner)[-1][3]
    first = override(client, staff, target, {"capacity": 100}).json
    before = events(owner)
    clock.advance(60)

    again = override(client, staff, target, {"capacity": 100})

    assert again.status_code == 200
    assert again.json == first
    assert events(owner) == before


def test_fr_occ_01_withdrawn_cancelled_or_started_trip_rejected(
    client, owner, token, line, todays_runs
):
    started = todays_runs["09:30"]
    owner.execute("UPDATE trips SET status = 'cancelled' WHERE id = %s", (todays_runs["23:30"],))
    cancelled = todays_runs["23:30"]
    line_id, _ = line
    withdrawn_schedule = published(
        client, token(), line_id, priority=1, valid_from="2026-12-08", valid_to="2026-12-08",
        trips=[{"departure": "12:00", "capacity": 80}],
    )
    assert withdraw(client, token(), withdrawn_schedule).status_code == 200
    [(_, _, status, withdrawn)] = trips(owner, withdrawn_schedule)
    assert status == "withdrawn"
    before = {trip_id: trip_row(owner, trip_id) for trip_id in (started, cancelled, withdrawn)}
    events_before = events(owner)

    for trip_id in (started, cancelled, withdrawn):
        response = override(client, token(), trip_id, {"capacity": 100})
        assert_error(response, 422, "TRIP_STATE_INVALID")
        assert contracts.validate_response(CAPACITY, "put", 422, response.json) == []

    assert {trip_id: trip_row(owner, trip_id) for trip_id in before} == before
    assert events(owner) == events_before
    assert_error(override(client, token(), uuid.uuid4(), {"capacity": 100}), 404,
                 "TRIP_NOT_FOUND")


@pytest.mark.parametrize(
    "payload",
    [{"capacity": 0}, {"capacity": 2.5}, {"capacity": "100"}, {}, {"capacity": True},
     {"capacity": 100, "status": "scheduled"}],
    ids=["zero", "fraction", "string", "missing", "bool", "unknown-field"],
)
def test_fr_occ_01_invalid_capacity_rejected(client, owner, staff, line, payload):
    line_id, _ = line
    published(client, staff, line_id)
    target = trips(owner)[-1][3]
    before = trip_row(owner, target)

    response = override(client, staff, target, payload)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(CAPACITY, "put", 400, response.json) == []
    assert trip_row(owner, target) == before


def test_nfr_sec_01_passenger_or_anonymous_cannot_override_capacity(
    client, owner, staff, passenger, line
):
    line_id, _ = line
    published(client, staff, line_id)
    target = trips(owner)[-1][3]
    before = trip_row(owner, target)

    assert_error(override(client, passenger, target, {"capacity": 100}), 403, "FORBIDDEN")
    assert_error(override(client, {}, target, {"capacity": 100}), 401, "AUTHENTICATION_REQUIRED")
    assert trip_row(owner, target) == before


# add-disruption-management: generation applies the disruptions that cover a trip ----------------


def line_cancellation(connection, line_id, starts_at, ends_at) -> str:
    return insert_disruption(
        connection, "cancellation", "Road works", starts_at, ends_at, line_ids=[line_id]
    )


def linked_trips(owner, disruption_id) -> set[str]:
    rows = owner.execute(
        "SELECT trip_id::text FROM disruption_trips WHERE disruption_id = %s", (disruption_id,)
    ).fetchall()
    return {row[0] for row in rows}


def test_fr_dis_06_trip_generated_cancelled_writes_scheduled_snapshot(
    client, owner, staff, line
):
    line_id, _ = line
    disruption_id = line_cancellation(
        owner, line_id, "2026-12-10T14:00:00Z", "2026-12-10T16:00:00Z"
    )
    before = events(owner)

    published(
        client, staff, line_id, valid_from="2026-12-10", valid_to="2026-12-10",
        trips=[{"departure": "13:40", "capacity": 80}, {"departure": "14:20", "capacity": 80}],
    )

    by_departure = {departure: (status, trip_id) for _, departure, status, trip_id in trips(owner)}
    assert by_departure["14:20"][0] == "cancelled"
    assert by_departure["13:40"][0] == "scheduled"
    assert linked_trips(owner, disruption_id) == {by_departure["14:20"][1]}
    written = [e for e in new_events(owner, before) if e["event_type"].startswith("core.trip.")]
    assert event_types(written) == ["core.trip.scheduled"] * 2
    [cancelled] = [e for e in written if e["data"]["trip_id"] == by_departure["14:20"][1]]
    assert cancelled["data"]["status"] == "cancelled"
    assert "cause_disruption_id" not in cancelled["data"]
    assert contracts.errors(event_schema("core.trip.scheduled"), cancelled) == []
    read = client.get(f"{TRIPS}/{by_departure['14:20'][1]}").json
    assert read["status"] == "cancelled"


def test_fr_dis_04_publication_waits_for_registration_on_same_line(
    client, core_db, owner, staff, line, clock
):
    # TD-008: registration holds the line FOR NO KEY UPDATE until it commits, so a publication of
    # the same line waits and then generates its trips with the cancellation applied. Here the
    # registration's line lock and rows are written directly; FEAT-CORE-06's service does the same.
    line_id, _ = line
    schedule_id = uuid.UUID(new_schedule(
        client, staff, line_id, valid_from="2026-12-10", valid_to="2026-12-10",
        trips=[{"departure": "14:20", "capacity": 80}],
    )["schedule_id"])

    def register(pair):
        connection, _ = pair
        connection.execute("SELECT id FROM lines WHERE id = %s FOR NO KEY UPDATE", (line_id,))
        line_cancellation(connection, line_id, "2026-12-10T14:00:00Z", "2026-12-10T16:00:00Z")

    outcomes = core_api.race(
        core_db, owner, lambda connection: (connection, schedule_service(connection, clock)),
        register,
        lambda pair: pair[1].publish(schedule_id, CORRELATION_ID),
    )

    assert outcomes == ("ok", "ok")
    [(_, _, status, _)] = trips(owner)
    assert status == "cancelled"
