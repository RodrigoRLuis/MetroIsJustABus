"""The audit trail of staff changes against a real database: one entry per committed command, none
for anything else, the change and its entry committed together, and the staff read.

Requirements: FR-HIS-03, FR-HIS-02, NFR-SEC-01, NFR-SEC-06, NFR-DAT-01, NFR-DAT-03; decisions TD-001
to TD-008 of add-history-and-audit. Every response is checked against core-v1.yaml, and every stored
entry against audit-entry-v1 (by `core_api.audit_entries`).
"""

import uuid
from datetime import datetime, timezone

import pytest

from core.app import create_app
from testsupport import contracts
from testsupport.clock import FixedClock
from testsupport.core_api import (
    LINES,
    STOPS,
    audit_entries,
    count,
    events,
    new_line,
    new_stops,
    timed,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
ACTOR = "0b7f3d52-6c1e-4f0a-9d8b-2e4c6a8f1b3d"
SCHEDULES = "/api/v1/admin/schedules"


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
    """Headers with a token of the role and account, and a fresh correlation id per call."""

    def issue(role: str = "staff", account_id: str = ACTOR) -> dict:
        value = app.extensions["core.token_issuer"].issue(uuid.UUID(account_id), role, clock())
        return {"Authorization": f"Bearer {value}", "X-Correlation-Id": str(uuid.uuid4())}

    return issue


@pytest.fixture
def staff(token):
    return token("staff")


def checked(response, path: str, method: str, status: int):
    """The response, after checking its status and body against core-v1.yaml."""
    assert response.status_code == status, response.get_data(as_text=True)
    assert not contracts.validate_response(path, method, status, response.json)
    return response.json


def assert_recorded(entry: dict, entity_type: str, action: str, headers: dict, body: dict) -> None:
    """TD-003: the actor, the request's correlation id, and the response body as snapshot."""
    assert (entry["entity_type"], entry["action"]) == (entity_type, action)
    assert entry["entity_id"] == body[f"{entity_type}_id"]
    assert entry["actor_account_id"] == ACTOR
    assert entry["correlation_id"] == headers["X-Correlation-Id"]
    assert entry["snapshot"] == body


# Stops and lines (task 4.2) ----------------------------------------------------------------------


def test_fr_his_03_stop_changes_recorded(client, owner, token, clock):
    calls = [token() for _ in range(3)]
    created = checked(
        client.post(STOPS, json={"name": "Rato", "latitude": 38.72, "longitude": -9.154},
                    headers=calls[0]),
        STOPS, "post", 201,
    )
    stop_path = f"{STOPS}/{created['stop_id']}"
    clock.advance(60)
    renamed = checked(
        client.patch(stop_path, json={"name": "Largo do Rato"}, headers=calls[1]),
        f"{STOPS}/{{stop_id}}", "patch", 200,
    )
    clock.advance(60)
    deactivated = checked(
        client.post(f"{stop_path}/deactivation", headers=calls[2]),
        f"{STOPS}/{{stop_id}}/deactivation", "post", 200,
    )

    entries = audit_entries(owner, created["stop_id"])
    assert len(entries) == 3
    for entry, action, headers, body in zip(
        entries, ("created", "updated", "deactivated"), calls, (created, renamed, deactivated),
        strict=True,
    ):
        assert_recorded(entry, "stop", action, headers, body)
        assert entry["occurred_at"] == body["updated_at"]


def test_fr_his_03_line_changes_recorded(client, owner, staff, token, clock):
    a, b, c = new_stops(client, staff, 3)
    calls = [token() for _ in range(3)]
    created = checked(
        client.post(LINES, json={"code": "74", "name": "Rato", "stops": timed([a, b])},
                    headers=calls[0]),
        LINES, "post", 201,
    )
    line_path = f"{LINES}/{created['line_id']}"
    clock.advance(60)
    updated = checked(
        client.patch(line_path, json={"stops": timed([a, b, c])}, headers=calls[1]),
        f"{LINES}/{{line_id}}", "patch", 200,
    )
    clock.advance(60)
    deactivated = checked(
        client.post(f"{line_path}/deactivation", headers=calls[2]),
        f"{LINES}/{{line_id}}/deactivation", "post", 200,
    )

    entries = audit_entries(owner, created["line_id"])
    assert len(entries) == 3
    for entry, action, headers, body in zip(
        entries, ("created", "updated", "deactivated"), calls, (created, updated, deactivated),
        strict=True,
    ):
        assert_recorded(entry, "line", action, headers, body)


def daily_departures(count_per_day: int) -> list[dict]:
    """Departures every hour from 05:00, so no trip of the window has started at NOW's day end."""
    return [{"departure": f"{5 + hour:02d}:00", "capacity": 60} for hour in range(count_per_day)]


def test_fr_his_03_line_edit_recompute_writes_one_entry(client, owner, staff, token):
    stop_ids = new_stops(client, staff, 3)
    line_id = new_line(client, staff, stop_ids, minutes=[0, 10, 20])
    schedule = client.post(SCHEDULES, json={
        "line_id": line_id, "name": "Every day", "days_of_week": [1, 2, 3, 4, 5, 6, 7],
        "valid_from": "2026-12-08", "valid_to": "2027-03-07", "priority": 0,
        "trips": daily_departures(12),
    }, headers=staff)
    assert schedule.status_code == 201, schedule.json
    published = client.post(
        f"{SCHEDULES}/{schedule.json['schedule_id']}/publication", headers=staff
    )
    assert published.status_code == 200, published.json
    trips = count(owner, "trips")
    assert trips == 90 * 12
    entries_before = len(audit_entries(owner))

    edit = token()
    body = checked(
        client.patch(f"{LINES}/{line_id}", json={"stops": timed(stop_ids, [0, 12, 25])},
                     headers=edit),
        f"{LINES}/{{line_id}}", "patch", 200,
    )

    entries = audit_entries(owner)
    assert len(entries) == entries_before + 1
    (entry,) = [e for e in entries if e["correlation_id"] == edit["X-Correlation-Id"]]
    assert_recorded(entry, "line", "updated", edit, body)
    written = [e for e in events(owner) if e["correlation_id"] == edit["X-Correlation-Id"]]
    # One line event and one event per recomputed trip, all tied to the one entry.
    assert len(written) == trips + 1
    assert {e["event_type"] for e in written} == {"core.line.updated", "core.trip.scheduled"}


# Schedules (task 4.3) ----------------------------------------------------------------------------


def schedule_input(line_id: str, **changes) -> dict:
    return {
        "line_id": line_id, "name": "Line 74 weekdays", "days_of_week": [1, 2, 3, 4, 5],
        "valid_from": "2026-12-07", "valid_to": "2026-12-18", "priority": 0,
        "trips": [{"departure": "07:15", "capacity": 80}, {"departure": "23:30", "capacity": 40}],
        **changes,
    }


@pytest.fixture
def line_id(client, staff):
    return new_line(client, staff, new_stops(client, staff, 3), minutes=[0, 10, 20])


def test_fr_his_03_schedule_changes_recorded(client, owner, token, line_id, clock):
    calls = [token() for _ in range(5)]
    created = checked(
        client.post(SCHEDULES, json=schedule_input(line_id), headers=calls[0]),
        SCHEDULES, "post", 201,
    )
    path = f"{SCHEDULES}/{created['schedule_id']}"
    clock.advance(60)
    published = checked(
        client.post(f"{path}/publication", headers=calls[1]),
        f"{SCHEDULES}/{{schedule_id}}/publication", "post", 200,
    )
    clock.advance(60)
    withdrawn = checked(
        client.post(f"{path}/withdrawal", headers=calls[2]),
        f"{SCHEDULES}/{{schedule_id}}/withdrawal", "post", 200,
    )
    # A draft created and discarded: entries, but no event (TD-002).
    discarded = checked(
        client.post(SCHEDULES, json=schedule_input(line_id, priority=1), headers=calls[3]),
        SCHEDULES, "post", 201,
    )
    clock.advance(60)
    dropped = checked(
        client.post(f"{SCHEDULES}/{discarded['schedule_id']}/withdrawal", headers=calls[4]),
        f"{SCHEDULES}/{{schedule_id}}/withdrawal", "post", 200,
    )

    entries = audit_entries(owner, created["schedule_id"])
    assert len(entries) == 3
    for entry, action, headers, body in zip(
        entries, ("created", "published", "withdrawn"), calls[:3], (created, published, withdrawn),
        strict=True,
    ):
        assert_recorded(entry, "schedule", action, headers, body)
    draft_entries = audit_entries(owner, discarded["schedule_id"])
    assert [entry["action"] for entry in draft_entries] == ["created", "withdrawn"]
    assert_recorded(draft_entries[0], "schedule", "created", calls[3], discarded)
    assert_recorded(draft_entries[1], "schedule", "withdrawn", calls[4], dropped)
    draft_calls = {calls[3]["X-Correlation-Id"], calls[4]["X-Correlation-Id"]}
    assert not [e for e in events(owner) if e["correlation_id"] in draft_calls]


# Trips (task 4.4) --------------------------------------------------------------------------------

CAPACITY = "/api/v1/admin/trips/{trip_id}/capacity"


@pytest.fixture
def trip_id(client, staff, line_id) -> str:
    """A trip of tomorrow, 2026-12-08, which has not started at NOW."""
    schedule = client.post(
        SCHEDULES, json=schedule_input(line_id, valid_from="2026-12-08", valid_to="2026-12-08"),
        headers=staff,
    )
    assert schedule.status_code == 201, schedule.json
    published = client.post(
        f"{SCHEDULES}/{schedule.json['schedule_id']}/publication", headers=staff
    )
    assert published.status_code == 200, published.json
    trips = client.get(f"/api/v1/trips?line_id={line_id}").json["items"]
    return sorted(trips, key=lambda trip: trip["stops"][0]["scheduled_at"])[0]["trip_id"]


def test_fr_his_03_capacity_override_recorded(client, owner, token, trip_id, clock):
    clock.advance(60)
    headers = token()
    body = checked(
        client.put(CAPACITY.format(trip_id=trip_id), json={"capacity": 120}, headers=headers),
        CAPACITY, "put", 200,
    )

    (entry,) = audit_entries(owner, trip_id)
    assert_recorded(entry, "trip", "capacity_overridden", headers, body)
    assert entry["snapshot"]["capacity"] == 120
    assert entry["occurred_at"] == body["updated_at"]


def test_fr_his_03_same_capacity_records_nothing(client, owner, token, trip_id, clock):
    path = CAPACITY.format(trip_id=trip_id)
    checked(client.put(path, json={"capacity": 120}, headers=token()), CAPACITY, "put", 200)
    clock.advance(60)

    again = checked(client.put(path, json={"capacity": 120}, headers=token()), CAPACITY, "put", 200)

    assert again["capacity"] == 120
    assert [entry["action"] for entry in audit_entries(owner, trip_id)] == ["capacity_overridden"]


# Disruptions (task 4.5) --------------------------------------------------------------------------

DISRUPTIONS = "/api/v1/admin/disruptions"
DISRUPTION = f"{DISRUPTIONS}/{{disruption_id}}"


def cancellation(line_id: str, **changes) -> dict:
    return {
        "type": "cancellation", "description": "Line 74 does not run on Tuesday.",
        "starts_at": "2026-12-08T00:00:00Z", "ends_at": "2026-12-09T00:00:00Z",
        "line_ids": [line_id], **changes,
    }


def test_fr_his_03_disruption_changes_recorded(client, owner, token, line_id, clock):
    calls = [token() for _ in range(5)]
    first = checked(client.post(DISRUPTIONS, json=cancellation(line_id), headers=calls[0]),
                    DISRUPTIONS, "post", 201)
    path = f"{DISRUPTIONS}/{first['disruption_id']}"
    clock.advance(60)
    updated = checked(client.patch(path, json={"description": "Line 74 stops on Tuesday."},
                                   headers=calls[1]), DISRUPTION, "patch", 200)
    clock.advance(60)
    resolved = checked(client.post(f"{path}/resolution", headers=calls[2]),
                       f"{DISRUPTION}/resolution", "post", 200)
    second = checked(
        client.post(DISRUPTIONS, json=cancellation(line_id, starts_at="2026-12-10T00:00:00Z",
                                                   ends_at=None), headers=calls[3]),
        DISRUPTIONS, "post", 201,
    )
    clock.advance(60)
    withdrawn = checked(
        client.post(f"{DISRUPTIONS}/{second['disruption_id']}/withdrawal", headers=calls[4]),
        f"{DISRUPTION}/withdrawal", "post", 200,
    )

    entries = audit_entries(owner, first["disruption_id"]) + audit_entries(
        owner, second["disruption_id"]
    )
    actions = ("registered", "updated", "resolved", "registered", "withdrawn")
    bodies = (first, updated, resolved, second, withdrawn)
    assert len(entries) == 5
    for entry, action, headers, body in zip(entries, actions, calls, bodies, strict=True):
        assert_recorded(entry, "disruption", action, headers, body)


def test_fr_his_03_replayed_key_keeps_one_entry(client, owner, token, line_id, clock):
    body = cancellation(line_id)
    first = checked(
        client.post(DISRUPTIONS, json=body, headers={**token(), "Idempotency-Key": "k1"}),
        DISRUPTIONS, "post", 201,
    )
    clock.advance(60)
    again = checked(
        client.post(DISRUPTIONS, json=body, headers={**token(), "Idempotency-Key": "k1"}),
        DISRUPTIONS, "post", 201,
    )

    assert again == first
    assert [entry["action"] for entry in audit_entries(owner, first["disruption_id"])] == [
        "registered"
    ]


# Failures and rejections (task 4.6) --------------------------------------------------------------


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code


def network_state(owner) -> tuple:
    """Everything a stop or line write can change, trips and their stop times included."""
    return tuple(
        owner.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
        for table in ("stops", "lines", "line_stops", "trips", "trip_stop_times", "outbox_events")
    )


def test_fr_his_03_audit_write_failure_rolls_back_stop_creation(client, owner, staff):
    owner.execute("REVOKE INSERT ON audit_entries FROM core_app")

    response = client.post(STOPS, json={"name": "Rato", "latitude": 38.72, "longitude": -9.154},
                           headers=staff)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert not contracts.validate_response(STOPS, "post", 503, response.json)
    assert (count(owner, "stops"), count(owner, "audit_entries")) == (0, 0)
    assert events(owner, "core.stop.created") == []


def test_fr_his_03_audit_write_failure_rolls_back_line_recompute(client, owner, staff, line_id):
    schedule_id = client.post(SCHEDULES, json=schedule_input(line_id), headers=staff).json[
        "schedule_id"
    ]
    published = client.post(f"{SCHEDULES}/{schedule_id}/publication", headers=staff)
    assert published.status_code == 200, published.json
    stop_ids = [stop["stop_id"] for stop in client.get(f"/api/v1/lines/{line_id}").json["stops"]]
    before, entries_before = network_state(owner), audit_entries(owner)
    owner.execute("REVOKE INSERT ON audit_entries FROM core_app")

    response = client.patch(f"{LINES}/{line_id}", json={"stops": timed(stop_ids, [0, 15, 30])},
                            headers=staff)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert count(owner, "trips") > 0
    assert network_state(owner) == before
    assert audit_entries(owner) == entries_before


def test_fr_his_03_rejected_requests_record_nothing(client, owner, staff, token, line_id):
    stop_in_use = client.get(f"/api/v1/lines/{line_id}").json["stops"][0]["stop_id"]
    first = client.post(DISRUPTIONS, json=cancellation(line_id),
                        headers={**staff, "Idempotency-Key": "k1"})
    assert first.status_code == 201, first.json
    closed = f"{DISRUPTIONS}/{first.json['disruption_id']}"
    assert client.post(f"{closed}/resolution", headers=staff).status_code == 200
    entries = audit_entries(owner)

    rejected = [
        (client.post(STOPS, json={"name": "Rato"}, headers=token()), 400, "VALIDATION_ERROR"),
        (client.patch(f"{STOPS}/{uuid.uuid4()}", json={"name": "Rato"}, headers=token()),
         404, "STOP_NOT_FOUND"),
        (client.post(DISRUPTIONS, json=cancellation(line_id, description="Another body."),
                     headers={**token(), "Idempotency-Key": "k1"}),
         409, "IDEMPOTENCY_CONFLICT"),
        (client.post(f"{STOPS}/{stop_in_use}/deactivation", headers=token()),
         422, "STOP_IN_USE"),
        (client.post(f"{closed}/withdrawal", headers=token()), 422, "DISRUPTION_CLOSED"),
    ]

    for response, status, code in rejected:
        assert_error(response, status, code)
    assert audit_entries(owner) == entries


def test_nfr_sec_01_passenger_or_anonymous_write_records_nothing(
    client, owner, staff, token, line_id
):
    stop_id = client.get(f"/api/v1/lines/{line_id}").json["stops"][0]["stop_id"]
    writes = [
        lambda headers: client.post(
            STOPS, json={"name": "Rato", "latitude": 38.72, "longitude": -9.154}, headers=headers
        ),
        lambda headers: client.patch(f"{STOPS}/{stop_id}", json={"name": "Rato"}, headers=headers),
        lambda headers: client.post(f"{LINES}/{line_id}/deactivation", headers=headers),
        lambda headers: client.post(SCHEDULES, json=schedule_input(line_id), headers=headers),
        lambda headers: client.post(DISRUPTIONS, json=cancellation(line_id), headers=headers),
    ]
    entries = audit_entries(owner)

    for write in writes:
        assert_error(write(token("passenger")), 403, "FORBIDDEN")
        assert_error(write({}), 401, "AUTHENTICATION_REQUIRED")
    assert audit_entries(owner) == entries
