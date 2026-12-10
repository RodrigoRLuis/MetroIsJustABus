"""The audit trail of staff changes against a real database: one entry per committed command, none
for anything else, the change and its entry committed together, and the staff read.

Requirements: FR-HIS-03, FR-HIS-02, NFR-SEC-01, NFR-SEC-06, NFR-DAT-01, NFR-DAT-03; decisions TD-001
to TD-008 of add-history-and-audit. Every response is checked against core-v1.yaml, and every stored
entry against audit-entry-v1 (by `core_api.audit_entries`).
"""

import logging
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest
from psycopg.types.json import Jsonb

from core.accounts.repository import AccountRepository
from core.accounts.service import AccountService
from core.app import create_app
from core.audit.anonymise import BATCH_SIZE, AuditAnonymisation
from core.database import DependencyUnavailable, connect
from core.worker import Worker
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
from testsupport.worker import drive

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
ACTOR = "0b7f3d52-6c1e-4f0a-9d8b-2e4c6a8f1b3d"
SCHEDULES = "/api/v1/admin/schedules"
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"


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
    # Only the rolling window is generated, 2026-12-08 to 2026-12-13 at NOW (TD-003 of
    # add-rolling-trip-generation).
    assert trips == 6 * 12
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


def test_fr_his_03_concurrent_change_records_nothing(client, owner, core_db, staff, line_id):
    entries = audit_entries(owner)

    # The line lock is held before the request starts, so the registration waits for it past the
    # lock timeout every time.
    with core_db.connect_owner() as holder:
        holder.execute("SELECT 1 FROM lines WHERE id = %s FOR UPDATE", (line_id,))
        response = client.post(DISRUPTIONS, json=cancellation(line_id), headers=staff)
        holder.rollback()

    assert_error(response, 409, "CONCURRENT_CHANGE")
    assert audit_entries(owner) == entries


def test_fr_his_03_preview_reads_and_login_record_nothing(
    client, owner, core_db, clock, staff, line_id, trip_id
):
    registered = client.post(DISRUPTIONS, json=cancellation(line_id), headers=staff).json
    schedule_id = client.get(f"/api/v1/trips/{trip_id}").json["schedule_id"]
    stop_id = client.get(f"/api/v1/lines/{line_id}").json["stops"][0]["stop_id"]
    with connect(core_db.app_url) as connection:
        AccountService(AccountRepository(connection), clock).create(
            "staff@example.org", "correct horse battery", "Staff", "staff"
        )
    entries = audit_entries(owner)
    reads = [
        STOPS, LINES, SCHEDULES,
        f"{SCHEDULES}/{schedule_id}", DISRUPTIONS, f"{DISRUPTIONS}/{registered['disruption_id']}",
        "/api/v1/admin/audit-entries", "/api/v1/stops", f"/api/v1/stops/{stop_id}",
        f"/api/v1/stops/{stop_id}/departures", "/api/v1/lines", f"/api/v1/lines/{line_id}",
        f"/api/v1/lines/{line_id}/timetable?date=2026-12-08", "/api/v1/disruptions",
        "/api/v1/trips", f"/api/v1/trips/{trip_id}",
    ]

    for path in reads:
        response = client.get(path, headers=staff)
        assert response.status_code == 200, (path, response.json)
    preview = client.post(f"{DISRUPTIONS}/preview", json=cancellation(line_id), headers=staff)
    assert preview.status_code == 200, preview.json
    login = client.post(
        "/api/v1/sessions",
        json={"email": "staff@example.org", "password": "correct horse battery"},
    )
    assert login.status_code == 200, login.json

    assert audit_entries(owner) == entries


# The staff read (task 5.1) -----------------------------------------------------------------------

AUDIT = "/api/v1/admin/audit-entries"
OTHER_ACTOR = "7d2e4f60-8a1b-4c3d-9e5f-0a1b2c3d4e5f"


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def snapshot_of(entity_type: str, entity_id: str, occurred_at: str) -> dict:
    """A snapshot that conforms to the entity's schema, as a command would have stored it."""
    if entity_type == "line":
        stops = [{"sequence": n, "stop_id": str(uuid.uuid4()), "travel_minutes": 5 * (n - 1)}
                 for n in (1, 2)]
        return {"line_id": entity_id, "code": "74", "name": "Rato - Amoreiras",
                "status": "active", "stops": stops, "updated_at": occurred_at}
    return {"stop_id": entity_id, "name": "Rato", "latitude": 38.72, "longitude": -9.154,
            "status": "active", "updated_at": occurred_at}


def store_entry(owner, occurred_at: str, actor: str | None = ACTOR, entity_type: str = "stop",
                entity_id: str | None = None, action: str = "created") -> str:
    """An entry as a staff command stores it; the owner role writes it, so a test can place it at
    any instant without running the command."""
    entity_id = entity_id or str(uuid.uuid4())
    return str(owner.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING audit_entry_id",
        (utc(occurred_at), actor, entity_type, entity_id, action, str(uuid.uuid4()),
         Jsonb(snapshot_of(entity_type, entity_id, occurred_at))),
    ).fetchone()[0])


def read(client, headers, query: str = "") -> dict:
    return checked(client.get(AUDIT + query, headers=headers), AUDIT, "get", 200)


def read_all(client, headers, limit: int, cursor: str | None = None) -> list[list[str]]:
    """The ids of every page from the cursor on, following next_cursor until it is null."""
    pages = []
    while True:
        query = f"?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        page = read(client, headers, query)
        pages.append([item["audit_entry_id"] for item in page["items"]])
        cursor = page["next_cursor"]
        if cursor is None:
            return pages
        # A cursor that never runs out is a paging defect: fail instead of looping.
        assert len(pages) < 50, "next_cursor never became null"


def test_fr_his_02_audit_entries_newest_first(client, owner, staff):
    ids = [store_entry(owner, f"2026-12-08T09:{minute}:00Z") for minute in ("00", "05", "10")]

    page = read(client, staff)

    assert [item["audit_entry_id"] for item in page["items"]] == ids[::-1]
    assert [item["occurred_at"] for item in page["items"]] == [
        "2026-12-08T09:10:00Z", "2026-12-08T09:05:00Z", "2026-12-08T09:00:00Z",
    ]
    assert page["next_cursor"] is None


def test_fr_his_02_entity_history_over_date_range(client, owner, staff):
    line_id = str(uuid.uuid4())
    for day, action in (("01", "created"), ("03", "updated"), ("05", "deactivated")):
        store_entry(owner, f"2026-12-{day}T10:00:00Z", entity_type="line", entity_id=line_id,
                    action=action)
    store_entry(owner, "2026-12-03T11:00:00Z", entity_type="line", action="updated")
    store_entry(owner, "2026-12-03T12:00:00Z", entity_id=line_id)  # same id, other type

    page = read(client, staff, f"?entity_type=line&entity_id={line_id}"
                               "&from=2026-12-02T00:00:00Z&until=2026-12-05T00:00:00Z")

    assert [(item["entity_id"], item["action"]) for item in page["items"]] == [
        (line_id, "updated")
    ]


def test_fr_his_02_filter_by_actor(client, owner, staff):
    mine = [store_entry(owner, f"2026-12-08T09:0{n}:00Z") for n in range(3)]
    store_entry(owner, "2026-12-08T09:05:00Z", actor=OTHER_ACTOR)
    store_entry(owner, "2026-12-08T09:06:00Z", actor=None)  # anonymised

    page = read(client, staff, f"?actor_account_id={ACTOR}")

    assert [item["audit_entry_id"] for item in page["items"]] == mine[::-1]
    assert {item["actor_account_id"] for item in page["items"]} == {ACTOR}


def test_nfr_dat_03_audit_bounds_with_offset_compared_in_utc(client, owner, staff):
    store_entry(owner, "2026-10-25T00:30:00Z")
    later = store_entry(owner, "2026-10-25T01:30:00Z")

    # 03:00+01:00 is 02:00Z: the offsets are applied before comparing, on the day the clocks go
    # back. "+" is encoded, or the query string would read it as a space.
    page = read(
        client, staff, "?from=2026-10-25T01:00:00%2B00:00&until=2026-10-25T03:00:00%2B01:00"
    )

    assert [item["audit_entry_id"] for item in page["items"]] == [later]


def test_fr_his_02_paging_returns_each_entry_once(client, owner, staff):
    # Two entries per second, so the id breaks every tie in the order.
    owner.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " SELECT '2026-12-08T09:00:00Z'::timestamptz + (n / 2) * interval '1 second', %s, 'stop',"
        "   gen_random_uuid(), 'created', 'cid-' || n, '{}'::jsonb"
        " FROM generate_series(1, 250) AS n",
        (ACTOR,),
    )
    expected = [str(row[0]) for row in owner.execute(
        "SELECT audit_entry_id FROM audit_entries ORDER BY occurred_at DESC, audit_entry_id DESC"
    )]
    # The snapshots above are placeholders, so the pages are read without the schema check of
    # the stop snapshot: only the order and the paging are under test here.
    pages, query = [], "?limit=100"
    while query is not None:
        response = client.get(AUDIT + query, headers=staff)
        assert response.status_code == 200, response.json
        pages.append([item["audit_entry_id"] for item in response.json["items"]])
        cursor = response.json["next_cursor"]
        query = f"?limit=100&cursor={cursor}" if cursor else None
        assert len(pages) < 10, "next_cursor never became null"

    assert [len(page) for page in pages] == [100, 100, 50]
    assert [entry_id for page in pages for entry_id in page] == expected


def test_fr_his_02_new_entry_while_paging_skips_nothing(client, owner, staff):
    existing = [store_entry(owner, f"2026-12-08T09:0{n}:00Z") for n in range(5)]
    first = read(client, staff, "?limit=2")
    store_entry(owner, "2026-12-08T10:00:00Z")

    rest = read_all(client, staff, limit=2, cursor=first["next_cursor"])

    seen = [item["audit_entry_id"] for item in first["items"]] + [i for p in rest for i in p]
    assert seen == existing[::-1]


def test_nfr_sec_06_audit_read_returns_no_name_or_email(client, owner, staff):
    owner.execute(
        "INSERT INTO accounts (id, email, password_hash, role, display_name)"
        " VALUES (%s, 'ana.staff@example.org', 'hash', 'staff', 'Ana Staff')",
        (ACTOR,),
    )
    store_entry(owner, "2026-12-08T09:00:00Z")
    anonymised = store_entry(owner, "2024-11-30T09:00:00Z", actor=None, entity_type="line",
                             action="updated")

    response = client.get(AUDIT, headers=staff)
    page = checked(response, AUDIT, "get", 200)

    text = response.get_data(as_text=True)
    assert "ana.staff@example.org" not in text and "Ana Staff" not in text
    assert [item["actor_account_id"] for item in page["items"]] == [ACTOR, None]
    old = page["items"][1]
    assert old["audit_entry_id"] == anonymised
    assert old["snapshot"]["stops"] and old["snapshot"]["code"] == "74"


def test_nfr_com_05_audit_read_database_down_503(owner, clock, token):
    # Built inside the test so that the token issuer is the down app's own.
    down = create_app(database_url=UNREACHABLE, clock=clock).test_client()
    value = down.application.extensions["core.token_issuer"].issue(uuid.UUID(ACTOR), "staff",
                                                                   clock())
    response = down.get(AUDIT, headers={"Authorization": f"Bearer {value}"})

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert not contracts.validate_response(AUDIT, "get", 503, response.json)


YEARLY_ENTRIES = 100_000
RARE_ACTOR = "2f4a6c8e-1b3d-4f5a-8c7e-9d0b1a2c3e4f"


def test_fr_his_02_audit_read_at_yearly_volume(client, owner, staff, capsys):
    """TD-003 and Risks: a year of entries (a few hundred a day), five actors in turn, and a
    rare one whose 10 entries are the year's oldest, so its filter scans the whole time index.
    Every read must answer 200 inside the 150 ms statement timeout; the times go to review.md.
    """
    owner.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " SELECT '2025-12-08T00:00:00Z'::timestamptz + n * interval '315 seconds',"
        "   (ARRAY[%s, %s, %s, %s, %s])[1 + n %% 5]::uuid, 'stop', gen_random_uuid(), 'updated',"
        "   'cid-' || n, '{}'::jsonb"
        " FROM generate_series(1, %s) AS n",
        (ACTOR, OTHER_ACTOR, str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
         YEARLY_ENTRIES - 10),
    )
    owner.execute(
        "UPDATE audit_entries SET actor_account_id = %s WHERE audit_entry_id IN ("
        " SELECT audit_entry_id FROM audit_entries ORDER BY occurred_at LIMIT 10)",
        (RARE_ACTOR,),
    )
    owner.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " SELECT '2025-12-08T00:00:00Z'::timestamptz - n * interval '1 minute', %s, 'stop',"
        "   gen_random_uuid(), 'updated', 'cid-rare-' || n, '{}'::jsonb"
        " FROM generate_series(1, 10) AS n",
        (RARE_ACTOR,),
    )
    owner.execute("ANALYZE audit_entries")
    assert count(owner, "audit_entries") == YEARLY_ENTRIES

    timings = {}
    for name, query in (
        ("unfiltered", "?limit=100"),
        ("frequent actor", f"?actor_account_id={ACTOR}&limit=100"),
        ("rare actor", f"?actor_account_id={RARE_ACTOR}&limit=100"),
    ):
        started = time.perf_counter()
        response = client.get(AUDIT + query, headers=staff)
        timings[name] = (time.perf_counter() - started) * 1000
        assert response.status_code == 200, (name, response.json)
        expected = 20 if name == "rare actor" else 100
        assert len(response.json["items"]) == expected, name

    with capsys.disabled():
        print("\nAudit read at 100,000 entries: "
              + ", ".join(f"{name} {ms:.1f} ms" for name, ms in timings.items()))


# Anonymisation after two years (NFR-DAT-01, NFR-SEC-06, NFR-DAT-03; TD-006) ----------------------
#
# The task runs as core-worker runs it: on core_app's connection, so the column grant of migration
# 012 is what lets it through.

RUN_AT = utc("2026-12-09T03:00:00Z")


def anonymisation(core_db, **kwargs) -> AuditAnonymisation:
    return AuditAnonymisation(partial(connect, core_db.app_url), **kwargs)


def stored(owner) -> dict[str, tuple]:
    rows = owner.execute(
        "SELECT audit_entry_id, occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot FROM audit_entries"
    )
    return {str(row[0]): row[1:] for row in rows}


def actors(owner) -> dict[str, str | None]:
    return {entry_id: row[1] and str(row[1]) for entry_id, row in stored(owner).items()}


def store_old_entries(owner, count_: int, before: datetime) -> None:
    owner.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " SELECT %s::timestamptz - n * interval '1 second', %s, 'stop', gen_random_uuid(),"
        "   'updated', 'cid-' || n, '{}'::jsonb"
        " FROM generate_series(1, %s) AS n",
        (before, ACTOR, count_),
    )


def test_nfr_dat_01_only_entries_older_than_two_years_anonymised(core_db, owner):
    older = store_entry(owner, "2024-12-08T23:59:59Z")
    exactly = store_entry(owner, "2024-12-09T03:00:00Z")
    newer = store_entry(owner, "2024-12-09T03:00:01Z")
    before = stored(owner)

    anonymisation(core_db).run_once(RUN_AT)

    assert actors(owner) == {older: None, exactly: ACTOR, newer: ACTOR}
    after = stored(owner)
    # Every other field of the anonymised entry is as it was: only the actor (index 1) changed.
    assert after[older][:1] + after[older][2:] == before[older][:1] + before[older][2:]
    assert after[exactly] == before[exactly] and after[newer] == before[newer]


def test_nfr_dat_01_anonymise_twice_changes_nothing(core_db, owner, caplog):
    store_entry(owner, "2024-12-08T23:59:59Z")
    store_entry(owner, "2025-06-01T00:00:00Z")
    task = anonymisation(core_db)
    task.run_once(RUN_AT)
    first = stored(owner)

    with caplog.at_level(logging.INFO, logger="core.audit.anonymise"):
        task.run_once(RUN_AT)

    assert stored(owner) == first
    assert caplog.records[-1].getMessage().startswith("Anonymised the actor of 0 audit entries")


def test_nfr_dat_01_anonymise_2500_entries_in_batches(core_db, owner, capsys):
    store_old_entries(owner, 2500, utc("2024-12-01T00:00:00Z"))
    recent = store_entry(owner, "2026-12-08T09:00:00Z")
    owner.execute("ANALYZE audit_entries")
    durations: list[float] = []

    @contextmanager
    def timed_connect():
        started = time.perf_counter()
        with connect(core_db.app_url) as connection:
            yield connection
        durations.append(time.perf_counter() - started)

    AuditAnonymisation(timed_connect).run_once(RUN_AT)

    # 2,500 in five full batches of 500, then a short one that ends the run; each its own
    # transaction under core's 150 ms statement timeout.
    assert len(durations) == 2500 // BATCH_SIZE + 1
    remaining = owner.execute(
        "SELECT count(*) FROM audit_entries WHERE actor_account_id IS NOT NULL"
    ).fetchone()[0]
    assert remaining == 1 and actors(owner)[recent] == ACTOR
    slowest = max(durations)
    with capsys.disabled():
        print(f"\nAnonymisation of 2500 entries: {len(durations)} batches,"
              f" slowest {slowest * 1000:.1f} ms")
    assert slowest < 0.150


def test_nfr_dat_01_interrupted_run_keeps_committed_batches(core_db, owner, tmp_path):
    store_old_entries(owner, 1200, utc("2024-12-01T00:00:00Z"))
    opened: list[str] = []

    @contextmanager
    def down_after_first_batch():
        # The first batch commits; then the database is unreachable (a refused port) until the
        # worker's retry.
        opened.append("connect")
        url = UNREACHABLE if len(opened) == 2 else core_db.app_url
        with connect(url) as connection:
            yield connection

    task = AuditAnonymisation(down_after_first_batch)
    with pytest.raises(DependencyUnavailable):
        task.run_once(RUN_AT)

    # The committed batch stays anonymised, and no entry is half changed: an entry has its actor or
    # has none, with every other field as stored.
    values = actors(owner).values()
    assert sum(actor is None for actor in values) == BATCH_SIZE
    assert set(values) == {None, ACTOR}

    # The next run, here in the worker, anonymises the rest.
    worker = Worker([task], lambda: RUN_AT, heartbeat_file=tmp_path / "alive")
    drive(worker, RUN_AT, RUN_AT + timedelta(seconds=1))

    assert set(actors(owner).values()) == {None}


def test_nfr_dat_03_entry_in_repeated_hour_compared_in_utc(core_db, owner):
    # 01:30Z on 27 October 2024 is 01:30 in Lisbon the second time round: the clocks went back from
    # 02:00 to 01:00 at 01:00Z. Two years and one second later, in UTC, it is due.
    repeated_hour = store_entry(owner, "2024-10-27T01:30:00Z")
    one_second_later = store_entry(owner, "2024-10-27T01:30:02Z")

    anonymisation(core_db).run_once(utc("2026-10-27T01:30:01Z"))

    assert actors(owner) == {repeated_hour: None, one_second_later: ACTOR}


# Staff account creation (add-staff-account-creation, TD-005) -------------------------------------

ADMIN_ACCOUNTS = "/api/v1/admin/accounts"
NEW_STAFF = {"email": "rui@example.org", "password": "correct-horse-2", "display_name": "Rui"}


def test_fr_his_03_staff_account_creation_recorded_without_personal_data(client, owner, staff):
    created = checked(
        client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=staff), ADMIN_ACCOUNTS, "post", 201
    )

    (entry,) = audit_entries(owner)
    assert (entry["entity_type"], entry["action"]) == ("account", "created")
    assert entry["entity_id"] == created["account_id"]
    assert entry["actor_account_id"] == ACTOR
    assert entry["correlation_id"] == staff["X-Correlation-Id"]
    assert entry["occurred_at"] == created["created_at"]
    # Unlike other entities, not the response body: it holds the email and name (TD-005).
    assert entry["snapshot"] == {
        "account_id": created["account_id"], "role": "staff", "created_at": created["created_at"],
    }

    response = client.get(f"{AUDIT}?entity_id={created['account_id']}", headers=staff)
    page = checked(response, AUDIT, "get", 200)
    assert [item["audit_entry_id"] for item in page["items"]] == [entry["audit_entry_id"]]
    text = response.get_data(as_text=True)
    assert NEW_STAFF["email"] not in text and NEW_STAFF["display_name"] not in text


def test_fr_his_03_rejected_account_creation_records_nothing(client, owner, staff, token):
    client.post("/api/v1/accounts", json={**NEW_STAFF, "email": "ana@example.org"})
    assert checked(client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=staff),
                   ADMIN_ACCOUNTS, "post", 201)
    entries = audit_entries(owner)
    accounts_before = count(owner, "accounts")

    rejected = [
        (client.post(ADMIN_ACCOUNTS, json={**NEW_STAFF, "email": "ANA@example.org"},
                     headers=token()), 409, "EMAIL_ALREADY_REGISTERED"),
        (client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=token()),
         409, "EMAIL_ALREADY_REGISTERED"),
        (client.post(ADMIN_ACCOUNTS, json={**NEW_STAFF, "password": "x" * 11}, headers=token()),
         400, "VALIDATION_ERROR"),
        (client.post(ADMIN_ACCOUNTS, json={**NEW_STAFF, "email": "new@example.org"},
                     headers=token("passenger")), 403, "FORBIDDEN"),
        (client.post(ADMIN_ACCOUNTS, json={**NEW_STAFF, "email": "new@example.org"}),
         401, "AUTHENTICATION_REQUIRED"),
    ]

    for response, status, code in rejected:
        assert_error(response, status, code)
        assert not contracts.validate_response(ADMIN_ACCOUNTS, "post", status, response.json)
    assert audit_entries(owner) == entries
    assert count(owner, "accounts") == accounts_before


def test_fr_his_03_audit_write_failure_rolls_back_account_creation(client, owner, staff, token):
    owner.execute("REVOKE INSERT ON audit_entries FROM core_app")

    response = client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=staff)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert not contracts.validate_response(ADMIN_ACCOUNTS, "post", 503, response.json)
    assert (count(owner, "accounts"), count(owner, "audit_entries")) == (0, 0)

    # Nothing was created, so the same request succeeds once the audit trail is writable again.
    owner.execute("GRANT INSERT ON audit_entries TO core_app")
    again = client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=token())
    checked(again, ADMIN_ACCOUNTS, "post", 201)


def test_fr_his_02_filter_audit_by_account_entity(client, owner, staff):
    stop = checked(
        client.post(STOPS, json={"name": "Rato", "latitude": 38.72, "longitude": -9.154},
                    headers=staff),
        STOPS, "post", 201,
    )
    created = checked(
        client.post(ADMIN_ACCOUNTS, json=NEW_STAFF, headers=staff), ADMIN_ACCOUNTS, "post", 201
    )
    assert {entry["entity_id"] for entry in audit_entries(owner)} == {
        stop["stop_id"], created["account_id"],
    }

    page = read(client, staff, "?entity_type=account")

    assert [(item["entity_id"], item["action"]) for item in page["items"]] == [
        (created["account_id"], "created")
    ]
