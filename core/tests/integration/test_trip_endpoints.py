"""Trip read endpoints against a real, migrated core database (NFR-COM-03, NFR-COM-01, NFR-DAT-03;
TD-006, TD-014), and the rule that a started trip keeps its scheduled times (FR-NET-07, FR-HIS-01;
TD-004 and TD-007 of add-schedules-and-trips)."""

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from core.app import create_app
from core.audit.log import AuditLog
from core.network.repository import NetworkRepository
from core.network.service import NetworkService
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.schedules.service import ScheduleService
from core.trips.repository import TripRepository
from core.trips.service import TripService
from core.trips.timing import stop_times
from testsupport import core_api
from testsupport.clock import FixedClock, TickingClock
from testsupport.contracts import validate_response
from testsupport.core_api import CORRELATION_ID, LINES, new_line, new_stops, timed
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


# FR-NET-07, FR-HIS-01: a started trip keeps its scheduled times ----------------------------------

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
SCHEDULES = "/api/v1/admin/schedules"


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def staff_app(core_db, clock):
    return create_app(database_url=core_db.app_url, clock=clock)


@pytest.fixture
def staff_client(staff_app):
    return staff_app.test_client()


@pytest.fixture
def staff(staff_app, clock):
    """Staff headers issued at the clock's current instant (tokens last 30 minutes)."""

    def issue() -> dict:
        value = staff_app.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", clock())
        return {"Authorization": f"Bearer {value}", "X-Correlation-Id": CORRELATION_ID}

    return issue


@pytest.fixture
def planned(staff_client, staff, clock):
    """At 09:00Z on Monday 2026-12-07, line 15E (A 0, B 40, C 75) and a published schedule for
    2026-12-07 and 2026-12-08 with runs at 09:30 and 23:30. The clock is then at 10:00Z, when
    today's 09:30 run is between stops."""
    clock.now = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    headers = staff()
    stop_ids = new_stops(staff_client, headers, 3)
    line_id = new_line(staff_client, headers, stop_ids, minutes=[0, 40, 75])
    response = staff_client.post(SCHEDULES, headers=headers, json={
        "line_id": line_id, "name": "Line 15E", "days_of_week": [1, 2], "priority": 0,
        "valid_from": "2026-12-07", "valid_to": "2026-12-08",
        "trips": [{"departure": "09:30", "capacity": 80}, {"departure": "23:30", "capacity": 40}],
    })
    assert response.status_code == 201, response.json
    publication = staff_client.post(
        f"{SCHEDULES}/{response.json['schedule_id']}/publication", headers=headers
    )
    assert publication.status_code == 200, publication.json
    clock.now = NOW
    return SimpleNamespace(line_id=line_id, stop_ids=stop_ids, trips=trips_by_run(staff_client))


def trips_by_run(client) -> dict[tuple[str, str], dict]:
    """(service_day, departure) -> trip snapshot, for every trip core lists."""
    items = all_pages(client, {})
    return {(trip["service_day"], trip["stops"][0]["local_time"]): trip for trip in items}


def edit_line(client, headers, line_id, stop_ids, minutes) -> None:
    response = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed(stop_ids, minutes)}, headers=headers
    )
    assert response.status_code == 200, response.json


def test_fr_net_07_started_trip_keeps_scheduled_times_after_line_edit(
    staff_client, staff, planned
):
    a, b, c = planned.stop_ids
    running = planned.trips[("2026-12-07", "09:30")]
    assert running["stops"][0]["expected_at"] < "2026-12-07T10:00:00Z"
    [d] = new_stops(staff_client, staff(), 1)

    edit_line(staff_client, staff(), planned.line_id, [a, d, b, c], [0, 20, 45, 80])

    assert staff_client.get(f"/api/v1/trips/{running['trip_id']}").json == running


def test_fr_his_01_past_trip_reads_as_it_ran_after_line_edit(
    staff_client, staff, planned, clock
):
    a, b, c = planned.stop_ids
    ran = planned.trips[("2026-12-07", "23:30")]
    clock.now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    edit_line(staff_client, staff(), planned.line_id, [a, c], [0, 60])

    after = staff_client.get(f"/api/v1/trips/{ran['trip_id']}").json
    assert after == ran
    assert [stop["stop_id"] for stop in after["stops"]] == [a, b, c]
    assert [stop["local_time"] for stop in after["stops"]] == ["23:30", "24:10", "24:45"]
    # Tomorrow's 23:30 run had not started: it follows the edit.
    later = staff_client.get(
        f"/api/v1/trips/{planned.trips[('2026-12-08', '23:30')]['trip_id']}"
    ).json
    assert [stop["stop_id"] for stop in later["stops"]] == [a, c]


def test_fr_net_07_unstarted_trip_recomputed_keeps_identity(
    staff_client, staff, planned, clock
):
    a, b, c = planned.stop_ids
    before = planned.trips[("2026-12-08", "09:30")]
    clock.advance(60)

    edit_line(staff_client, staff(), planned.line_id, [a, b, c], [0, 50, 90])

    after = staff_client.get(f"/api/v1/trips/{before['trip_id']}").json
    identity = ("trip_id", "line_id", "schedule_id", "service_day", "status", "capacity")
    assert {key: after[key] for key in identity} == {key: before[key] for key in identity}
    assert (after["updated_at"], before["updated_at"]) == (
        "2026-12-07T10:01:00Z", "2026-12-07T09:00:00Z"
    )
    assert [stop["scheduled_at"] for stop in after["stops"]] == [
        "2026-12-08T09:30:00Z", "2026-12-08T10:20:00Z", "2026-12-08T11:00:00Z"
    ]
    instants = [stop["scheduled_at"] for stop in after["stops"]]
    assert instants == sorted(instants)


def services(connection, clock) -> SimpleNamespace:
    outbox = Outbox(connection)
    repository = ScheduleRepository(connection)
    planner = TripPlanner(repository, outbox)
    audit = AuditLog(connection, core_api.TEST_ACTOR)
    return SimpleNamespace(
        network=NetworkService(NetworkRepository(connection), clock, outbox, planner, audit),
        schedules=ScheduleService(repository, planner, clock, outbox, audit=audit),
        trips=TripService(TripRepository(connection), clock, outbox, audit=audit),
    )


def unstarted_trips_match_line(owner, line_id) -> bool:
    line = [
        (stop_id, minutes) for stop_id, minutes in owner.execute(
            "SELECT stop_id, travel_minutes FROM line_stops WHERE line_id = %s ORDER BY sequence",
            (line_id,),
        ).fetchall()
    ]
    rows = owner.execute(
        "SELECT trips.id, trips.service_day, schedule_trips.departure_minutes FROM trips"
        " JOIN schedule_trips ON schedule_trips.id = trips.schedule_trip_id"
        " JOIN trip_stop_times first ON first.trip_id = trips.id AND first.sequence = 1"
        " WHERE trips.line_id = %s AND trips.status = 'scheduled' AND first.expected_at > %s",
        (line_id, NOW),
    ).fetchall()
    assert rows, "the line has unstarted trips"
    for trip_id, service_day, departure in rows:
        stored = owner.execute(
            "SELECT sequence, stop_id, local_minutes, scheduled_at FROM trip_stop_times"
            " WHERE trip_id = %s ORDER BY sequence",
            (trip_id,),
        ).fetchall()
        expected = [
            (stop.sequence, stop.stop_id, stop.local_minutes, stop.scheduled_at)
            for stop in stop_times(service_day, departure, line)
        ]
        if stored != expected:
            return False
    return True


@pytest.mark.parametrize("first", ["line-edit-first", "publication-first"])
def test_fr_net_07_line_edit_races_publication_trips_match_line(
    core_db, seed, staff_client, staff, planned, clock, first
):
    a, b, c = planned.stop_ids
    response = staff_client.post(SCHEDULES, headers=staff(), json={
        "line_id": planned.line_id, "name": "Christmas", "days_of_week": [4], "priority": 1,
        "valid_from": "2026-12-24", "valid_to": "2026-12-24",
        "trips": [{"departure": "09:00", "capacity": 60}],
    })
    schedule_id = uuid.UUID(response.json["schedule_id"])
    line_id = uuid.UUID(planned.line_id)
    stops = [(uuid.UUID(a), 0), (uuid.UUID(b), 45), (uuid.UUID(c), 90)]

    def edit(service):
        service.network.update_line(line_id, {"stops": stops}, CORRELATION_ID)

    def publish(service):
        service.schedules.publish(schedule_id, CORRELATION_ID)

    calls = (edit, publish) if first == "line-edit-first" else (publish, edit)
    outcomes = core_api.race(
        core_db, seed, lambda connection: services(connection, clock), *calls
    )

    assert outcomes == ("ok", "ok")
    assert unstarted_trips_match_line(seed, planned.line_id)
    published = seed.execute(
        "SELECT count(*) FROM trips WHERE schedule_id = %s AND status = 'scheduled'",
        (schedule_id,),
    ).fetchone()[0]
    assert published == 1


def newest_trip_event(owner, trip_id: str) -> dict:
    trip_events = [
        event for event in core_api.events(owner) if event["data"].get("trip_id") == trip_id
    ]
    return trip_events[-1]


@pytest.mark.parametrize("first", ["override-first", "line-edit-first"])
def test_nfr_rel_03_capacity_override_races_line_edit(
    core_db, seed, staff_client, planned, first
):
    a, b, c = planned.stop_ids
    trip = planned.trips[("2026-12-08", "09:30")]
    assert trip["capacity"] == 80
    trip_id = uuid.UUID(trip["trip_id"])
    line_id = uuid.UUID(planned.line_id)
    stops = [(uuid.UUID(a), 0), (uuid.UUID(b), 45), (uuid.UUID(c), 90)]

    def override(service):
        service.trips.override_capacity(trip_id, 100, CORRELATION_ID)

    def edit(service):
        service.network.update_line(line_id, {"stops": stops}, CORRELATION_ID)

    calls = (override, edit) if first == "override-first" else (edit, override)
    clock = TickingClock(NOW)
    outcomes = core_api.race(
        core_db, seed, lambda connection: services(connection, clock), *calls
    )

    assert outcomes == ("ok", "ok")
    after = staff_client.get(f"/api/v1/trips/{trip_id}").json
    assert after["capacity"] == 100
    assert [stop["scheduled_at"] for stop in after["stops"]] == [
        "2026-12-08T09:30:00Z", "2026-12-08T10:15:00Z", "2026-12-08T11:00:00Z"
    ]
    # Ticketing keeps the snapshot with the newest occurred_at: it must be core's row.
    assert newest_trip_event(seed, str(trip_id))["data"] == after


@pytest.mark.parametrize("first", ["override-first", "publication-first"])
def test_nfr_rel_03_capacity_override_races_override_publication(
    core_db, seed, staff_client, staff, planned, first
):
    trip_id = uuid.UUID(planned.trips[("2026-12-08", "09:30")]["trip_id"])
    response = staff_client.post(SCHEDULES, headers=staff(), json={
        "line_id": planned.line_id, "name": "Tuesday works", "days_of_week": [2],
        "priority": 1, "valid_from": "2026-12-08", "valid_to": "2026-12-08",
        "trips": [{"departure": "12:00", "capacity": 60}],
    })
    assert response.status_code == 201, response.json
    schedule_id = uuid.UUID(response.json["schedule_id"])

    def override(service):
        service.trips.override_capacity(trip_id, 100, CORRELATION_ID)

    def publish(service):
        service.schedules.publish(schedule_id, CORRELATION_ID)

    calls = (override, publish) if first == "override-first" else (publish, override)
    clock = TickingClock(NOW)
    outcomes = core_api.race(
        core_db, seed, lambda connection: services(connection, clock), *calls
    )

    after = staff_client.get(f"/api/v1/trips/{trip_id}").json
    assert after["status"] == "withdrawn"
    if first == "override-first":
        assert outcomes == ("ok", "ok")
        assert after["capacity"] == 100
    else:
        assert outcomes == ("ok", "TripStateInvalid")
        assert after["capacity"] == 80
    newest = newest_trip_event(seed, str(trip_id))
    assert (newest["event_type"], newest["data"]) == ("core.trip.withdrawn", after)
