"""Staff network management against a real, migrated core database (FR-NET-01, FR-NET-02,
FR-NET-05..07, NFR-SEC-01, NFR-REL-02, NFR-REL-03, NFR-DAT-03; TD-001 to TD-012 of
add-network-management)."""

import threading
import uuid
from datetime import date, datetime, timezone

import psycopg
import pytest

from core.app import create_app
from core.network.repository import NetworkRepository
from core.network.service import NetworkService
from core.outbox import Outbox
from platform_common.runtime import utc_instant
from testsupport import contracts
from testsupport.clock import FixedClock
from testsupport.core_seed import instant, seed_trip

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
STOPS = "/api/v1/admin/stops"
LINES = "/api/v1/admin/lines"
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
CORRELATION_ID = "3c0a6f9e-2b7d-4e51-8a3f-9d6c1b2e4f70"
STOP_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "stop-v2.schema.json")
LINE_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "line-v2.schema.json")


def event_schema(event_type: str) -> str:
    """Schema of the version core writes for network events (TD-013)."""
    return contracts.uri(contracts.CONTRACTS / "events" / f"{event_type}-v2.schema.json")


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


def assert_error(response, status, code):
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code


def events(owner, event_type: str | None = None) -> list[dict]:
    rows = owner.execute(
        "SELECT event_id, event_type, event_version, occurred_at, producer, correlation_id, data"
        " FROM outbox_events"
        + (" WHERE event_type = %s" if event_type else "")
        + " ORDER BY occurred_at, event_type",
        (event_type,) if event_type else (),
    ).fetchall()
    return [
        {
            "event_id": str(row[0]),
            "event_type": row[1],
            "event_version": row[2],
            "occurred_at": utc_instant(row[3]),
            "producer": row[4],
            "correlation_id": row[5],
            "data": row[6],
        }
        for row in rows
    ]


def count(owner, table: str) -> int:
    return owner.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def rows(owner, table: str) -> list:
    return owner.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()


def stop_status(owner, stop_id) -> str:
    return owner.execute("SELECT status FROM stops WHERE id = %s", (stop_id,)).fetchone()[0]


def line_row(owner, line_id) -> tuple:
    return owner.execute(
        "SELECT code, name, status, updated_at FROM lines WHERE id = %s", (line_id,)
    ).fetchone()


def line_sequence(owner, line_id) -> list[str]:
    result = owner.execute(
        "SELECT stop_id FROM line_stops WHERE line_id = %s ORDER BY sequence", (line_id,)
    )
    return [str(row[0]) for row in result]


def line_travel_times(owner, line_id) -> list[int]:
    result = owner.execute(
        "SELECT travel_minutes FROM line_stops WHERE line_id = %s ORDER BY sequence", (line_id,)
    )
    return [row[0] for row in result]


def timed(stop_ids, minutes=None) -> list[dict]:
    """Stops of a line request, 5 minutes apart unless travel times are given."""
    minutes = minutes or [5 * index for index in range(len(stop_ids))]
    return [
        {"stop_id": stop_id, "travel_minutes": value} for stop_id, value in zip(stop_ids, minutes)
    ]


def snapshot_stops(stop_ids, minutes) -> list[dict]:
    """Stops of a Line snapshot: the request's stops numbered from 1."""
    return [
        {"sequence": sequence, **stop}
        for sequence, stop in enumerate(timed(stop_ids, minutes), start=1)
    ]


def new_stop(client, headers, name="Rossio", latitude=38.714, longitude=-9.139) -> str:
    response = client.post(
        STOPS, json={"name": name, "latitude": latitude, "longitude": longitude}, headers=headers
    )
    assert response.status_code == 201, response.json
    return response.json["stop_id"]


def new_stops(client, headers, count: int) -> list[str]:
    return [new_stop(client, headers, f"Stop {index}") for index in range(count)]


def new_line(
    client, headers, stop_ids, code="15E", name="Praça do Comércio - Algés", minutes=None
) -> str:
    response = client.post(
        LINES, json={"code": code, "name": name, "stops": timed(stop_ids, minutes)}, headers=headers
    )
    assert response.status_code == 201, response.json
    return response.json["line_id"]


def retire_line(owner, line_id) -> None:
    owner.execute("UPDATE lines SET status = 'deactivated' WHERE id = %s", (line_id,))


def deactivate_stop(client, headers, stop_id):
    return client.post(f"{STOPS}/{stop_id}/deactivation", headers=headers)


def deactivate_line(client, headers, line_id):
    return client.post(f"{LINES}/{line_id}/deactivation", headers=headers)


def trip_at(owner, stop_times, service_day=date(2026, 12, 7), status="scheduled", line_id=None):
    """Seed a trip on its own retired line, so only the trip can keep its stops in use."""
    seeded = seed_trip(owner, service_day=service_day, stop_times=stop_times, line_id=line_id)
    if line_id is None:
        retire_line(owner, seeded.line_id)
    owner.execute("UPDATE trips SET status = %s WHERE id = %s", (status, seeded.trip_id))
    return seeded


def insert_diversion(owner, stop_id, alternative_stop_id, *, starts_at="2026-12-07T06:00:00Z",
                     ends_at=None, resolved_at=None, withdrawn_at=None) -> None:
    disruption_id = owner.execute(
        "INSERT INTO disruptions (type, description, starts_at, ends_at, resolved_at,"
        " withdrawn_at) VALUES ('diversion', 'Road works', %s, %s, %s, %s) RETURNING id",
        tuple(instant(value) if value else None
              for value in (starts_at, ends_at, resolved_at, withdrawn_at)),
    ).fetchone()[0]
    owner.execute(
        "INSERT INTO disruption_stops (disruption_id, stop_id, alternative_stop_id)"
        " VALUES (%s, %s, %s)",
        (disruption_id, stop_id, alternative_stop_id),
    )


def in_parallel(*calls):
    """Run the calls on threads released together; return their results in order."""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(index, call):
        barrier.wait()
        results[index] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


# FR-NET-01: create stops --------------------------------------------------------------------


def test_fr_net_01_staff_create_stop(client, owner, staff):
    response = client.post(
        STOPS,
        json={"name": "  Praça do Comércio ", "latitude": 38.707751, "longitude": -9.136592},
        headers=staff,
    )

    assert response.status_code == 201
    body = response.json
    assert contracts.validate_response(STOPS, "post", 201, body) == []
    assert uuid.UUID(body["stop_id"])
    assert {key: value for key, value in body.items() if key != "stop_id"} == {
        "name": "Praça do Comércio",
        "latitude": 38.707751,
        "longitude": -9.136592,
        "status": "active",
        "updated_at": "2026-12-07T10:00:00Z",
    }
    [event] = events(owner)
    assert event["event_type"] == "core.stop.created"
    assert event["data"] == body
    assert event["correlation_id"] == CORRELATION_ID
    assert event["event_version"] == 2
    assert contracts.errors(event_schema("core.stop.created"), event) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "   ", "latitude": 38.7, "longitude": -9.1},
        {"name": "Rossio", "longitude": -9.1},
        {"name": "Rossio", "latitude": 38.7, "longitude": None},
        {"name": "Rossio", "latitude": 91, "longitude": -9.1},
        {"name": "Rossio", "latitude": True, "longitude": -9.1},
        {"name": "Rossio", "latitude": 38.7, "longitude": -9.1, "status": "active"},
    ],
    ids=["blank-name", "no-latitude", "null-longitude", "latitude-range", "latitude-bool",
         "read-only-field"],
)
def test_fr_net_05_blank_name_or_missing_coordinates_rejected(client, owner, staff, payload):
    response = client.post(STOPS, json=payload, headers=staff)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(STOPS, "post", 400, response.json) == []
    assert count(owner, "stops") == 0
    assert events(owner) == []


def test_nfr_sec_01_passenger_or_anonymous_cannot_create_stop(client, owner, passenger):
    payload = {"name": "Rossio", "latitude": 38.7, "longitude": -9.1}

    assert_error(client.post(STOPS, json=payload, headers=passenger), 403, "FORBIDDEN")
    assert_error(client.post(STOPS, json=payload), 401, "AUTHENTICATION_REQUIRED")
    assert count(owner, "stops") == 0


def test_fr_net_01_database_down_create_stop_unavailable(owner, clock, token):
    client = create_app(database_url=UNREACHABLE, clock=clock).test_client()

    response = client.post(
        STOPS, json={"name": "Rossio", "latitude": 38.7, "longitude": -9.1}, headers=token()
    )

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(STOPS, "post", 503, response.json) == []
    assert count(owner, "stops") == 0
    assert events(owner) == []


def test_nfr_rel_02_outbox_failure_rolls_back_stop_creation(client, owner, staff):
    # The outbox insert now fails inside the creation's transaction.
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = client.post(
        STOPS, json={"name": "Rossio", "latitude": 38.7, "longitude": -9.1}, headers=staff
    )

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert count(owner, "stops") == 0
    assert events(owner) == []


# FR-NET-01: update stops --------------------------------------------------------------------


def test_fr_net_01_staff_rename_stop_trip_stop_times_unchanged(client, owner, staff, clock):
    seeded = trip_at(owner, [("12:00", "2026-12-07T12:00:00Z")])
    stop_id = seeded.stop_ids[0]
    owner.execute(
        "UPDATE stops SET latitude = 38.706, longitude = -9.145 WHERE id = %s", (stop_id,)
    )
    stop_times = rows(owner, "trip_stop_times")
    clock.advance(60)

    response = client.patch(f"{STOPS}/{stop_id}", json={"name": "Cais do Sodré"}, headers=staff)

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(f"{STOPS}/{{stop_id}}", "patch", 200, body) == []
    assert (body["stop_id"], body["name"]) == (stop_id, "Cais do Sodré")
    assert (body["latitude"], body["longitude"]) == (38.706, -9.145)
    assert body["updated_at"] == "2026-12-07T10:01:00Z"
    assert rows(owner, "trip_stop_times") == stop_times
    [event] = events(owner, "core.stop.updated")
    assert event["data"] == body
    assert contracts.errors(event_schema("core.stop.updated"), event) == []


def test_fr_net_01_update_deactivated_or_unknown_stop_rejected(client, owner, staff):
    stop_id = new_stop(client, staff)
    assert deactivate_stop(client, staff, stop_id).status_code == 200
    before, events_before = rows(owner, "stops"), events(owner)

    retired = client.patch(f"{STOPS}/{stop_id}", json={"name": "Other"}, headers=staff)
    unknown = client.patch(f"{STOPS}/{uuid.uuid4()}", json={"name": "Other"}, headers=staff)

    assert_error(retired, 422, "STOP_NOT_ACTIVE")
    assert contracts.validate_response(f"{STOPS}/{{stop_id}}", "patch", 422, retired.json) == []
    assert_error(unknown, 404, "STOP_NOT_FOUND")
    assert rows(owner, "stops") == before
    assert events(owner) == events_before


@pytest.mark.parametrize(
    "payload",
    [{}, {"status": "active"}, {"name": "  "}, {"latitude": None}, {"longitude": 181}],
    ids=["empty", "unknown-field", "blank-name", "null-latitude", "longitude-range"],
)
def test_fr_net_05_invalid_stop_update_rejected(client, owner, staff, payload):
    stop_id = new_stop(client, staff)
    before = rows(owner, "stops")

    response = client.patch(f"{STOPS}/{stop_id}", json=payload, headers=staff)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert rows(owner, "stops") == before
    assert_error(
        client.patch(f"{STOPS}/not-a-uuid", json={"name": "X"}, headers=staff),
        400,
        "VALIDATION_ERROR",
    )


def test_nfr_sec_01_passenger_cannot_update_stop(client, owner, staff, passenger):
    stop_id = new_stop(client, staff)
    before = rows(owner, "stops")

    response = client.patch(f"{STOPS}/{stop_id}", json={"name": "Other"}, headers=passenger)

    assert_error(response, 403, "FORBIDDEN")
    assert rows(owner, "stops") == before


# FR-NET-01, FR-NET-05: deactivate stops -------------------------------------------------------


def test_fr_net_01_deactivate_unused_stop(client, owner, staff, clock):
    # A trip that already passed the stop does not keep it in use, and keeps referring to it.
    seeded = trip_at(owner, [("07:15", "2026-12-07T07:15:00Z")])
    stop_id = seeded.stop_ids[0]
    clock.advance(60)

    response = deactivate_stop(client, staff, stop_id)

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(f"{STOPS}/{{stop_id}}/deactivation", "post", 200, body) == []
    assert (body["status"], body["updated_at"]) == ("deactivated", "2026-12-07T10:01:00Z")
    assert stop_status(owner, stop_id) == "deactivated"
    assert owner.execute(
        "SELECT count(*) FROM trip_stop_times WHERE stop_id = %s", (stop_id,)
    ).fetchone()[0] == 1
    [event] = events(owner, "core.stop.deactivated")
    assert event["data"] == body
    assert contracts.errors(event_schema("core.stop.deactivated"), event) == []


def test_fr_net_01_repeated_stop_deactivation_returns_same_snapshot(client, owner, staff, clock):
    stop_id = new_stop(client, staff)
    first = deactivate_stop(client, staff, stop_id)
    clock.advance(60)

    second = deactivate_stop(client, staff, stop_id)

    assert (first.status_code, second.status_code) == (200, 200)
    assert second.json == first.json
    assert len(events(owner, "core.stop.deactivated")) == 1


def test_fr_net_05_stop_on_active_line_in_use(client, owner, staff):
    a, b = new_stops(client, staff, 2)
    new_line(client, staff, [a, b])

    response = deactivate_stop(client, staff, a)

    assert_error(response, 422, "STOP_IN_USE")
    assert contracts.validate_response(
        f"{STOPS}/{{stop_id}}/deactivation", "post", 422, response.json
    ) == []
    assert stop_status(owner, a) == "active"
    assert events(owner, "core.stop.deactivated") == []


def test_fr_net_05_stop_only_on_deactivated_line_can_be_deactivated(client, owner, staff):
    a, b = new_stops(client, staff, 2)
    line_id = new_line(client, staff, [a, b])
    assert deactivate_line(client, staff, line_id).status_code == 200

    response = deactivate_stop(client, staff, a)

    assert response.status_code == 200
    assert response.json["status"] == "deactivated"


def test_nfr_dat_03_trip_after_midnight_keeps_stop_in_use(client, owner, token, clock):
    clock.now = datetime(2026, 12, 7, 23, 50, tzinfo=timezone.utc)
    seeded = trip_at(owner, [("24:35", "2026-12-08T00:35:00Z")])

    response = deactivate_stop(client, token(), seeded.stop_ids[0])

    assert_error(response, 422, "STOP_IN_USE")


def test_nfr_dat_03_trip_after_dst_change_keeps_stop_in_use(client, owner, token, clock):
    # Lisbon left summer time at 01:00Z that night, so local 03:30 is 03:30Z, not 02:30Z.
    clock.now = datetime(2026, 10, 25, 3, 0, tzinfo=timezone.utc)
    seeded = trip_at(
        owner, [("03:30", "2026-10-25T03:30:00Z")], service_day=date(2026, 10, 25)
    )

    response = deactivate_stop(client, token(), seeded.stop_ids[0])

    assert_error(response, 422, "STOP_IN_USE")


def test_fr_net_05_passed_cancelled_or_withdrawn_trips_do_not_keep_stop_in_use(
    client, owner, staff
):
    passed = trip_at(owner, [("09:59", "2026-12-07T09:59:00Z")])
    line_id = passed.line_id
    for status in ("cancelled", "withdrawn"):
        trip_at(owner, [("12:00", "2026-12-07T12:00:00Z")], status=status, line_id=line_id)

    response = deactivate_stop(client, staff, passed.stop_ids[0])

    assert response.status_code == 200
    assert response.json["status"] == "deactivated"


@pytest.mark.parametrize("use", ["planned-diversion", "future-trip-alternative"])
def test_fr_net_05_alternative_stop_of_open_diversion_or_future_trip_in_use(
    client, owner, staff, use
):
    alternative = new_stop(client, staff, "Alternative")
    seeded = trip_at(owner, [("12:00", "2026-12-07T12:00:00Z")])
    if use == "planned-diversion":
        # Planned for next week: no trip has picked it up yet.
        insert_diversion(owner, seeded.stop_ids[0], alternative, starts_at="2026-12-14T06:00:00Z")
    else:
        owner.execute(
            "UPDATE trip_stop_times SET not_served = true, alternative_stop_id = %s"
            " WHERE trip_id = %s",
            (alternative, seeded.trip_id),
        )

    response = deactivate_stop(client, staff, alternative)

    assert_error(response, 422, "STOP_IN_USE")
    assert stop_status(owner, alternative) == "active"


@pytest.mark.parametrize(
    "closure",
    [
        {"resolved_at": "2026-12-07T09:00:00Z"},
        {"withdrawn_at": "2026-12-07T09:00:00Z"},
        {"ends_at": "2026-12-07T09:30:00Z"},
    ],
    ids=["resolved", "withdrawn", "ended"],
)
def test_fr_net_05_alternative_stop_of_closed_diversion_not_in_use(client, owner, staff, closure):
    closed_stop, alternative = new_stop(client, staff, "Closed"), new_stop(client, staff, "Alt")
    insert_diversion(owner, closed_stop, alternative, **closure)

    response = deactivate_stop(client, staff, alternative)

    assert response.status_code == 200
    assert response.json["status"] == "deactivated"


def test_nfr_sec_01_passenger_or_anonymous_cannot_deactivate_stop(client, owner, staff, passenger):
    stop_id = new_stop(client, staff)

    assert_error(deactivate_stop(client, passenger, stop_id), 403, "FORBIDDEN")
    assert_error(deactivate_stop(client, {}, stop_id), 401, "AUTHENTICATION_REQUIRED")
    assert stop_status(owner, stop_id) == "active"


def test_nfr_rel_02_outbox_failure_keeps_stop_active(client, owner, staff):
    stop_id = new_stop(client, staff)
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = deactivate_stop(client, staff, stop_id)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert stop_status(owner, stop_id) == "active"
    assert events(owner, "core.stop.deactivated") == []


# FR-NET-01: staff list of stops ---------------------------------------------------------------


def test_fr_net_01_staff_list_stops_includes_deactivated(client, staff):
    ids = {name: new_stop(client, staff, name) for name in ("Rossio", "Alfama", "Belém")}
    deactivate_stop(client, staff, ids["Belém"])

    response = client.get(STOPS, headers=staff)

    assert response.status_code == 200
    assert contracts.validate_response(STOPS, "get", 200, response.json) == []
    items = response.json["items"]
    assert [item["name"] for item in items] == ["Alfama", "Belém", "Rossio"]
    assert [item["status"] for item in items] == ["active", "deactivated", "active"]
    for item in items:
        assert contracts.errors(STOP_SCHEMA, item) == []


def test_fr_net_01_staff_list_stops_filtered_by_status(client, staff):
    ids = {name: new_stop(client, staff, name) for name in ("Rossio", "Alfama", "Belém")}
    deactivate_stop(client, staff, ids["Alfama"])

    active = client.get(STOPS, query_string={"status": "active"}, headers=staff)
    retired = client.get(STOPS, query_string={"status": "deactivated"}, headers=staff)

    assert [item["name"] for item in active.json["items"]] == ["Belém", "Rossio"]
    assert [item["stop_id"] for item in retired.json["items"]] == [ids["Alfama"]]


def test_fr_net_01_invalid_status_filter_rejected(client, staff):
    for path in (STOPS, LINES):
        response = client.get(path, query_string={"status": "closed"}, headers=staff)
        assert_error(response, 400, "VALIDATION_ERROR")
        assert contracts.validate_response(path, "get", 400, response.json) == []


def test_nfr_sec_01_passenger_or_anonymous_cannot_list_admin_stops(client, passenger):
    assert_error(client.get(STOPS, headers=passenger), 403, "FORBIDDEN")
    assert_error(client.get(STOPS), 401, "AUTHENTICATION_REQUIRED")


# FR-NET-02, FR-NET-05: create lines -----------------------------------------------------------


def test_fr_net_02_staff_create_line_with_sequence(client, owner, staff):
    stop_ids = new_stops(client, staff, 3)

    response = client.post(
        LINES,
        json={
            "code": " 15E ",
            "name": "Praça do Comércio - Algés",
            "stops": timed(stop_ids, [0, 4, 9]),
        },
        headers=staff,
    )

    assert response.status_code == 201
    body = response.json
    assert contracts.validate_response(LINES, "post", 201, body) == []
    assert (body["code"], body["name"], body["status"]) == (
        "15E", "Praça do Comércio - Algés", "active"
    )
    assert body["stops"] == snapshot_stops(stop_ids, [0, 4, 9])
    assert line_sequence(owner, body["line_id"]) == stop_ids
    assert line_travel_times(owner, body["line_id"]) == [0, 4, 9]
    [event] = events(owner, "core.line.created")
    assert event["data"] == body
    assert event["correlation_id"] == CORRELATION_ID
    assert event["event_version"] == 2
    assert contracts.errors(event_schema("core.line.created"), event) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"code": "  "},
        {"name": ""},
        {"code": "x" * 21},
        {"stops": "single"},
        {"stops": "untimed"},
        {"stops": [{"stop_id": "not-a-uuid", "travel_minutes": 0},
                   {"stop_id": "not-a-uuid-either", "travel_minutes": 5}]},
        {"stops": "decimal"},
        {"stops": "decreasing"},
        {"stop_ids": "plain"},
        {"status": "active"},
    ],
    ids=[
        "blank-code", "blank-name", "long-code", "one-stop", "stop-without-travel-time",
        "not-uuid", "decimal-travel-time", "decreasing-travel-time", "stop-ids-field",
        "read-only-field",
    ],
)
def test_fr_net_05_invalid_line_input_rejected(client, owner, staff, changes):
    stop_ids = new_stops(client, staff, 3)
    payload = {"code": "7", "name": "Seven", "stops": timed(stop_ids), **changes}
    variants = {
        "single": timed(stop_ids[:1]),
        "untimed": [*timed(stop_ids[:2]), {"stop_id": stop_ids[2]}],
        "decimal": timed(stop_ids, [0, 2.5, 6]),
        "decreasing": timed(stop_ids, [0, 5, 3]),
    }
    if isinstance(payload["stops"], str):
        payload["stops"] = variants[payload["stops"]]
    if "stop_ids" in changes:
        # The request shape before travel times: stop ids only.
        del payload["stops"]
        payload["stop_ids"] = stop_ids

    response = client.post(LINES, json=payload, headers=staff)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(LINES, "post", 400, response.json) == []
    assert count(owner, "lines") == 0
    assert events(owner, "core.line.created") == []


def test_fr_net_05_line_code_taken_in_other_case(client, owner, staff):
    stop_ids = new_stops(client, staff, 2)
    new_line(client, staff, stop_ids, code="15E")

    created = client.post(
        LINES, json={"code": "15e", "name": "Other", "stops": timed(stop_ids)}, headers=staff
    )

    assert_error(created, 409, "LINE_CODE_TAKEN")
    assert contracts.validate_response(LINES, "post", 409, created.json) == []
    assert count(owner, "lines") == 1
    assert len(events(owner, "core.line.created")) == 1


@pytest.mark.parametrize(
    "changes", [{"code": "15F"}, {"code": "15F", "name": "Praça do Comércio - Belém"}],
    ids=["code-only", "code-and-name"],
)
def test_fr_net_07_line_code_cannot_change(client, owner, staff, changes):
    stop_ids = new_stops(client, staff, 2)
    line_id = new_line(client, staff, stop_ids, code="15E")
    before = line_row(owner, line_id)

    response = client.patch(f"{LINES}/{line_id}", json=changes, headers=staff)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(f"{LINES}/{{line_id}}", "patch", 400, response.json) == []
    assert line_row(owner, line_id) == before
    assert events(owner, "core.line.updated") == []


def test_fr_net_05_concurrent_line_creation_one_code_one_event(app, owner, staff):
    client = app.test_client()
    stop_ids = new_stops(client, staff, 2)
    payload = {"code": "7", "name": "Seven", "stops": timed(stop_ids)}
    first, second = app.test_client(), app.test_client()

    responses = in_parallel(
        lambda: first.post(LINES, json=payload, headers=staff),
        lambda: second.post(LINES, json=dict(payload, code="7"), headers=staff),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    loser = next(response for response in responses if response.status_code == 409)
    # CONCURRENT_CHANGE only if the first insert is held longer than the lock timeout (TD-012).
    assert loser.json["error"]["code"] in ("LINE_CODE_TAKEN", "CONCURRENT_CHANGE")
    assert count(owner, "lines") == 1
    assert len(events(owner, "core.line.created")) == 1


@pytest.mark.parametrize("kind", ["deactivated", "unknown"])
def test_fr_net_05_unknown_or_deactivated_stop_in_sequence_rejected(client, owner, staff, kind):
    a, b, c = new_stops(client, staff, 3)
    line_id = new_line(client, staff, [a, b])
    if kind == "deactivated":
        assert deactivate_stop(client, staff, c).status_code == 200
    else:
        c = str(uuid.uuid4())
    before = line_row(owner, line_id)

    created = client.post(
        LINES, json={"code": "7", "name": "Seven", "stops": timed([a, c])}, headers=staff
    )
    updated = client.patch(f"{LINES}/{line_id}", json={"stops": timed([a, c])}, headers=staff)

    assert_error(created, 422, "STOP_NOT_ACTIVE")
    assert_error(updated, 422, "STOP_NOT_ACTIVE")
    assert contracts.validate_response(f"{LINES}/{{line_id}}", "patch", 422, updated.json) == []
    assert count(owner, "lines") == 1
    assert line_row(owner, line_id) == before
    assert line_sequence(owner, line_id) == [a, b]


def test_nfr_sec_01_passenger_cannot_create_line(client, owner, staff, passenger):
    stop_ids = new_stops(client, staff, 2)
    payload = {"code": "7", "name": "Seven", "stops": timed(stop_ids)}

    assert_error(client.post(LINES, json=payload, headers=passenger), 403, "FORBIDDEN")
    assert_error(client.post(LINES, json=payload), 401, "AUTHENTICATION_REQUIRED")
    assert count(owner, "lines") == 0


def test_fr_net_02_database_down_create_line_unavailable(owner, clock, token):
    client = create_app(database_url=UNREACHABLE, clock=clock).test_client()
    payload = {"code": "7", "name": "Seven", "stops": timed([str(uuid.uuid4()), str(uuid.uuid4())])}

    response = client.post(LINES, json=payload, headers=token())

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(LINES, "post", 503, response.json) == []
    assert (count(owner, "lines"), count(owner, "line_stops")) == (0, 0)
    assert events(owner) == []


# FR-NET-02: update lines -----------------------------------------------------------


def test_fr_net_02_staff_rename_line(client, owner, staff, clock):
    stop_ids = new_stops(client, staff, 3)
    line_id = new_line(client, staff, stop_ids)
    clock.advance(60)

    response = client.patch(
        f"{LINES}/{line_id}", json={"name": "Praça do Comércio - Belém"}, headers=staff
    )

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(f"{LINES}/{{line_id}}", "patch", 200, body) == []
    assert (body["code"], body["name"]) == ("15E", "Praça do Comércio - Belém")
    assert body["stops"] == snapshot_stops(stop_ids, [0, 5, 10])
    assert body["updated_at"] == "2026-12-07T10:01:00Z"
    [event] = events(owner, "core.line.updated")
    assert event["data"] == body
    assert contracts.errors(event_schema("core.line.updated"), event) == []


def test_fr_net_02_replace_stop_sequence(client, owner, staff):
    a, b, c, d = new_stops(client, staff, 4)
    line_id = new_line(client, staff, [a, b, c], minutes=[0, 4, 9])

    response = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed([a, d, c], [0, 5, 9])}, headers=staff
    )

    assert response.status_code == 200
    assert response.json["stops"] == snapshot_stops([a, d, c], [0, 5, 9])
    assert line_sequence(owner, line_id) == [a, d, c]
    assert line_travel_times(owner, line_id) == [0, 5, 9]
    assert len(events(owner, "core.line.updated")) == 1


def schedule_state(owner) -> list:
    return [rows(owner, table) for table in (
        "schedules", "schedule_stops", "schedule_trips", "schedule_trip_stop_times", "trips",
        "trip_stop_times",
    )]


def test_fr_net_02_travel_time_change_is_one_update_event(client, owner, staff, clock):
    a, b, c = new_stops(client, staff, 3)
    line_id = new_line(client, staff, [a, b, c], minutes=[0, 4, 9])
    # A trip of the line: this change writes no schedule, trip or stop time (TD-008).
    seed_trip(
        owner,
        service_day=date(2026, 12, 8),
        line_id=line_id,
        stop_times=[(f"07:{m}", f"2026-12-08T07:{m}:00Z") for m in ("15", "19", "24")],
    )
    before, events_before = schedule_state(owner), events(owner)
    clock.advance(60)

    response = client.patch(
        f"{LINES}/{line_id}", json={"stops": timed([a, b, c], [0, 6, 11])}, headers=staff
    )

    assert response.status_code == 200
    body = response.json
    assert body["stops"] == snapshot_stops([a, b, c], [0, 6, 11])
    assert body["updated_at"] == "2026-12-07T10:01:00Z"
    assert line_travel_times(owner, line_id) == [0, 6, 11]
    new_events = events(owner)[len(events_before):]
    assert [event["event_type"] for event in new_events] == ["core.line.updated"]
    assert new_events[0]["data"] == body
    assert contracts.errors(event_schema("core.line.updated"), new_events[0]) == []
    assert schedule_state(owner) == before


def test_fr_net_02_update_deactivated_or_unknown_line_rejected(client, owner, staff):
    stop_ids = new_stops(client, staff, 2)
    line_id = new_line(client, staff, stop_ids)
    assert deactivate_line(client, staff, line_id).status_code == 200
    before, events_before = line_row(owner, line_id), events(owner)

    retired = client.patch(f"{LINES}/{line_id}", json={"name": "Other"}, headers=staff)
    unknown = client.patch(f"{LINES}/{uuid.uuid4()}", json={"name": "Other"}, headers=staff)

    assert_error(retired, 422, "LINE_NOT_ACTIVE")
    assert contracts.validate_response(f"{LINES}/{{line_id}}", "patch", 422, retired.json) == []
    assert_error(unknown, 404, "LINE_NOT_FOUND")
    assert line_row(owner, line_id) == before
    assert events(owner) == events_before


def test_nfr_sec_01_passenger_cannot_update_line(client, owner, staff, passenger):
    line_id = new_line(client, staff, new_stops(client, staff, 2))
    before = line_row(owner, line_id)

    response = client.patch(f"{LINES}/{line_id}", json={"name": "Other"}, headers=passenger)

    assert_error(response, 403, "FORBIDDEN")
    assert line_row(owner, line_id) == before


# FR-NET-02: deactivate lines ------------------------------------------------------------------


def line_trip(owner, line_id, stop_times, status="scheduled", service_day=date(2026, 12, 7)):
    seeded = seed_trip(owner, service_day=service_day, stop_times=stop_times, line_id=line_id)
    owner.execute("UPDATE trips SET status = %s WHERE id = %s", (status, seeded.trip_id))


def test_fr_net_02_deactivate_line_without_remaining_trips(client, owner, staff, clock):
    line_id = new_line(client, staff, new_stops(client, staff, 2))
    line_trip(
        owner, line_id, [("08:00", "2026-12-07T08:00:00Z"), ("09:59", "2026-12-07T09:59:00Z")]
    )
    for status in ("cancelled", "withdrawn"):
        line_trip(owner, line_id, [("12:00", "2026-12-07T12:00:00Z"),
                                   ("12:10", "2026-12-07T12:10:00Z")], status=status)
    kept = [rows(owner, table) for table in ("line_stops", "schedules", "trips", "trip_stop_times")]
    clock.advance(60)

    response = deactivate_line(client, staff, line_id)

    assert response.status_code == 200
    body = response.json
    assert contracts.validate_response(f"{LINES}/{{line_id}}/deactivation", "post", 200, body) == []
    assert (body["status"], body["updated_at"]) == ("deactivated", "2026-12-07T10:01:00Z")
    assert len(body["stops"]) == 2
    assert [
        rows(owner, table) for table in ("line_stops", "schedules", "trips", "trip_stop_times")
    ] == kept
    [event] = events(owner, "core.line.deactivated")
    assert event["data"] == body
    assert contracts.errors(event_schema("core.line.deactivated"), event) == []


def test_fr_net_02_line_with_trips_to_run_in_use(client, owner, staff):
    line_id = new_line(client, staff, new_stops(client, staff, 2))
    line_trip(
        owner, line_id, [("09:00", "2026-12-07T09:00:00Z"), ("18:00", "2026-12-07T18:00:00Z")]
    )
    trips_before = [rows(owner, "trips"), rows(owner, "trip_stop_times"), rows(owner, "schedules")]

    response = deactivate_line(client, staff, line_id)

    assert_error(response, 422, "LINE_IN_USE")
    assert contracts.validate_response(
        f"{LINES}/{{line_id}}/deactivation", "post", 422, response.json
    ) == []
    assert line_row(owner, line_id)[2] == "active"
    assert [rows(owner, "trips"), rows(owner, "trip_stop_times"), rows(owner, "schedules")] == (
        trips_before
    )
    assert events(owner, "core.line.deactivated") == []


def test_nfr_dat_03_trip_of_previous_service_day_keeps_line_in_use(client, owner, token, clock):
    staff = token()
    line_id = new_line(client, staff, new_stops(client, staff, 2))
    line_trip(
        owner, line_id, [("23:50", "2026-12-07T23:50:00Z"), ("24:35", "2026-12-08T00:35:00Z")]
    )
    clock.now = datetime(2026, 12, 8, 0, 10, tzinfo=timezone.utc)

    response = deactivate_line(client, token(), line_id)

    assert_error(response, 422, "LINE_IN_USE")


def test_fr_net_02_repeated_line_deactivation_writes_no_event(client, owner, staff, clock):
    line_id = new_line(client, staff, new_stops(client, staff, 2))
    first = deactivate_line(client, staff, line_id)
    clock.advance(60)

    second = deactivate_line(client, staff, line_id)

    assert (first.status_code, second.status_code) == (200, 200)
    assert second.json == first.json
    assert len(events(owner, "core.line.deactivated")) == 1


def test_nfr_sec_01_passenger_or_anonymous_cannot_deactivate_line(client, owner, staff, passenger):
    line_id = new_line(client, staff, new_stops(client, staff, 2))

    assert_error(deactivate_line(client, passenger, line_id), 403, "FORBIDDEN")
    assert_error(deactivate_line(client, {}, line_id), 401, "AUTHENTICATION_REQUIRED")
    assert line_row(owner, line_id)[2] == "active"


# FR-NET-02: staff list of lines ---------------------------------------------------------------


def test_fr_net_02_staff_list_lines_filtered_by_status(client, staff):
    stop_ids = new_stops(client, staff, 2)
    ids = {code: new_line(client, staff, stop_ids, code=code) for code in ("7", "15E", "3")}
    deactivate_line(client, staff, ids["7"])

    every = client.get(LINES, headers=staff)
    active = client.get(LINES, query_string={"status": "active"}, headers=staff)
    retired = client.get(LINES, query_string={"status": "deactivated"}, headers=staff)

    assert every.status_code == 200
    assert contracts.validate_response(LINES, "get", 200, every.json) == []
    assert [item["code"] for item in every.json["items"]] == ["15E", "3", "7"]
    assert [item["code"] for item in active.json["items"]] == ["15E", "3"]
    assert [item["line_id"] for item in retired.json["items"]] == [ids["7"]]
    for item in every.json["items"]:
        assert contracts.errors(LINE_SCHEMA, item) == []
        assert [stop["stop_id"] for stop in item["stops"]] == stop_ids


def test_nfr_sec_01_passenger_or_anonymous_cannot_list_admin_lines(client, passenger):
    assert_error(client.get(LINES, headers=passenger), 403, "FORBIDDEN")
    assert_error(client.get(LINES), 401, "AUTHENTICATION_REQUIRED")


# NFR-REL-03, TD-007: concurrent writes ---------------------------------------------------------


def wait_until_blocked(owner, pid: int) -> None:
    """Poll, without sleeping, until the backend waits for a lock another transaction holds."""
    for _ in range(100_000):
        state = owner.execute(
            "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", (pid,)
        ).fetchone()
        if state and state[0] == "Lock":
            return
    pytest.fail("the second transaction never waited for the first one's lock")


RACE_LOCK_TIMEOUT_MS = 30_000


def race(core_db, owner, clock, first, second) -> tuple[str, str]:
    """Run `first` in an open transaction, start `second` on another connection, and commit
    `first` only once `second` waits for its lock. Returns each outcome: "ok" or the error name.

    Plain connections without core's statement timeout and with a long lock timeout, so the wait
    for the lock cannot turn into a 503 or a CONCURRENT_CHANGE while the test polls for it.
    """
    outcomes = {}

    def network(connection):
        repository = NetworkRepository(connection, lock_timeout_ms=RACE_LOCK_TIMEOUT_MS)
        return NetworkService(repository, clock, Outbox(connection))

    def run(name, call, connection):
        try:
            call(network(connection))
            connection.commit()
            outcomes[name] = "ok"
        except Exception as error:  # noqa: BLE001 - the outcome is what the test compares
            connection.rollback()
            outcomes[name] = type(error).__name__

    with psycopg.connect(core_db.app_url) as holder, psycopg.connect(core_db.app_url) as racer:
        barrier = threading.Barrier(2)

        def second_side():
            barrier.wait()
            run("second", second, racer)

        thread = threading.Thread(target=second_side)
        thread.start()
        try:
            first(network(holder))
        finally:
            barrier.wait()
        wait_until_blocked(owner, racer.info.backend_pid)
        holder.commit()
        outcomes["first"] = "ok"
        thread.join(timeout=30)
        assert not thread.is_alive()
    return outcomes["first"], outcomes["second"]


def deactivated_stops_on_active_lines(owner) -> int:
    return owner.execute(
        "SELECT count(*) FROM line_stops JOIN lines ON lines.id = line_stops.line_id"
        " JOIN stops ON stops.id = line_stops.stop_id"
        " WHERE lines.status = 'active' AND stops.status = 'deactivated'"
    ).fetchone()[0]


@pytest.mark.parametrize("winner", ["deactivation-first", "line-update-first"])
def test_fr_net_05_stop_deactivation_races_line_update_no_deactivated_stop_on_active_line(
    client, core_db, owner, clock, staff, winner
):
    a, b, c, d = (uuid.UUID(stop_id) for stop_id in new_stops(client, staff, 4))
    line_id = uuid.UUID(new_line(client, staff, [str(a), str(b), str(c)]))

    def deactivate(service):
        service.deactivate_stop(d, CORRELATION_ID)

    def update(service):
        service.update_line(line_id, {"stops": [(a, 0), (d, 5), (c, 10)]}, CORRELATION_ID)

    if winner == "deactivation-first":
        assert race(core_db, owner, clock, deactivate, update) == ("ok", "StopNotActive")
        assert stop_status(owner, d) == "deactivated"
        assert line_sequence(owner, line_id) == [str(a), str(b), str(c)]
        assert events(owner, "core.line.updated") == []
    else:
        assert race(core_db, owner, clock, update, deactivate) == ("ok", "StopInUse")
        assert stop_status(owner, d) == "active"
        assert line_sequence(owner, line_id) == [str(a), str(d), str(c)]
        assert events(owner, "core.stop.deactivated") == []
    assert deactivated_stops_on_active_lines(owner) == 0


def test_fr_net_02_concurrent_edits_of_one_line_last_write_wins_two_events(
    client, core_db, owner, clock, staff
):
    line_id = uuid.UUID(new_line(client, staff, new_stops(client, staff, 2)))

    outcomes = race(
        core_db,
        owner,
        clock,
        lambda service: service.update_line(line_id, {"name": "First"}, CORRELATION_ID),
        lambda service: service.update_line(line_id, {"name": "Second"}, CORRELATION_ID),
    )

    assert outcomes == ("ok", "ok")
    assert line_row(owner, line_id)[1] == "Second"
    names = sorted(event["data"]["name"] for event in events(owner, "core.line.updated"))
    assert names == ["First", "Second"]


# NFR-REL-03, TD-012: lock waits that run out ---------------------------------------------------


def test_nfr_rel_03_lock_wait_past_timeout_is_concurrent_change(client, core_db, owner, staff):
    stop_id = new_stop(client, staff)
    events_before = events(owner)

    # The lock is taken and held before the request starts, so the request waits for it on every
    # run; the order comes from the sequence of calls, not from sleeping.
    with core_db.connect_owner() as holder:
        holder.execute("SELECT 1 FROM stops WHERE id = %s FOR UPDATE", (stop_id,))
        response = client.post(f"{STOPS}/{stop_id}/deactivation", headers=staff)
        holder.rollback()

    assert_error(response, 409, "CONCURRENT_CHANGE")
    assert contracts.validate_response(
        f"{STOPS}/{{stop_id}}/deactivation", "post", 409, response.json
    ) == []
    assert stop_status(owner, stop_id) == "active"
    assert events(owner) == events_before


def test_nfr_rel_03_slow_statement_without_lock_wait_is_unavailable(
    client, owner, staff, monkeypatch
):
    stop_id = new_stop(client, staff)

    def slow_check(self, stop_id, now):
        # Runs past core's statement timeout without waiting for any lock.
        self._execute("SELECT pg_sleep(1)")
        return False

    monkeypatch.setattr(NetworkRepository, "stop_in_use", slow_check)

    response = client.post(f"{STOPS}/{stop_id}/deactivation", headers=staff)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert stop_status(owner, stop_id) == "active"
    assert events(owner, "core.stop.deactivated") == []
