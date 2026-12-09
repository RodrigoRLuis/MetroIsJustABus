"""Staff disruption endpoints against a real, migrated core database (FR-DIS-01 to FR-DIS-07,
FR-INF-07, NFR-COM-06, NFR-REL-02, NFR-SEC-01; TD-005 to TD-009 of add-disruption-management).

The network is built through the API: line 3 serves Santos, Rato and Saldanha (0, 10 and 20
minutes); Cais do Sodré is an active stop off the line. One published schedule runs line 3 on
Monday 2026-12-07 at 07:15, 10:00, 15:00 and 21:00. Lisbon is on UTC in December, so local times
and UTC instants read the same."""

import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import pytest

from core.app import create_app
from core.audit.log import AuditLog
from core.disruptions.model import DisruptionInput
from core.disruptions.repository import DisruptionRepository
from core.disruptions.service import DisruptionWriter
from core.network.repository import NetworkRepository
from core.network.service import NetworkService
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from testsupport import consultation_volume as volume
from testsupport import contracts, core_api
from testsupport.clock import FixedClock
from testsupport.core_api import (
    CORRELATION_ID,
    STOPS,
    assert_error,
    count,
    event_schema,
    events,
    new_line,
    new_stop,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
DISRUPTIONS = "/api/v1/admin/disruptions"
PREVIEW = f"{DISRUPTIONS}/preview"
SCHEDULES = "/api/v1/admin/schedules"
DEPARTURES = ["07:15", "10:00", "15:00", "21:00"]
NOMINAL_START = date(2026, 12, 1)
# Long enough that a race's wait for a lock never turns into a CONCURRENT_CHANGE while the test
# polls for it.
RACE_LOCK_TIMEOUT_MS = 30_000


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def app(core_db, clock):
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
    def issue(role: str = "staff") -> dict:
        value = app.extensions["core.token_issuer"].issue(uuid.uuid4(), role, clock())
        return {"Authorization": f"Bearer {value}", "X-Correlation-Id": CORRELATION_ID}

    return issue


@pytest.fixture
def staff(token):
    return token("staff")


@dataclass(frozen=True)
class Network:
    line_id: str
    santos: str
    rato: str
    saldanha: str
    cais: str
    trips: dict[str, str]  # departure -> trip id


@pytest.fixture
def network(client, owner, staff) -> Network:
    santos, rato, saldanha, cais = (
        new_stop(client, staff, name) for name in ("Santos", "Rato", "Saldanha", "Cais do Sodré")
    )
    line_id = new_line(
        client, staff, [santos, rato, saldanha], code="3", name="Santos - Saldanha",
        minutes=[0, 10, 20],
    )
    schedule = client.post(SCHEDULES, headers=staff, json={
        "line_id": line_id,
        "name": "Line 3 Monday",
        "days_of_week": [1],
        "valid_from": "2026-12-07",
        "valid_to": "2026-12-07",
        "priority": 0,
        "trips": [{"departure": departure, "capacity": 80} for departure in DEPARTURES],
    })
    assert schedule.status_code == 201, schedule.json
    published = client.post(
        f"{SCHEDULES}/{schedule.json['schedule_id']}/publication", headers=staff
    )
    assert published.status_code == 200, published.json
    return Network(line_id, santos, rato, saldanha, cais, trips_by_departure(owner))


def trips_by_departure(owner) -> dict[str, str]:
    rows = owner.execute(
        "SELECT t.id::text, st.scheduled_at FROM trips t"
        " JOIN trip_stop_times st ON st.trip_id = t.id AND st.sequence = 1"
        " ORDER BY st.scheduled_at"
    ).fetchall()
    return {at.strftime("%H:%M"): trip_id for trip_id, at in rows}


def statuses(owner) -> dict[str, str]:
    return dict(owner.execute("SELECT id::text, status FROM trips").fetchall())


def stop_row(owner, trip_id: str, sequence: int) -> tuple:
    return owner.execute(
        "SELECT scheduled_at, expected_at, not_served, alternative_stop_id::text"
        " FROM trip_stop_times WHERE trip_id = %s AND sequence = %s",
        (trip_id, sequence),
    ).fetchone()


def state(owner) -> tuple:
    """Everything a disruption write can change."""
    return (
        count(owner, "disruptions"),
        count(owner, "disruption_lines"),
        count(owner, "disruption_stops"),
        count(owner, "disruption_trips"),
        sorted(owner.execute(
            "SELECT trip_id::text, sequence, expected_at, not_served FROM trip_stop_times"
        ).fetchall()),
        statuses(owner),
        events(owner),
    )


def diversion(network: Network, **changes) -> dict:
    return {
        "type": "diversion",
        "description": "Santos is not served because of road works; use Cais do Sodré.",
        "starts_at": "2026-12-07T06:00:00Z",
        "ends_at": "2026-12-07T20:00:00Z",
        "line_ids": [network.line_id],
        "stops": [{"stop_id": network.santos, "alternative_stop_id": network.cais}],
        **changes,
    }


def line_cancellation(network: Network, **changes) -> dict:
    return {
        "type": "cancellation",
        "description": "Line 3 does not run on Monday.",
        "starts_at": "2026-12-07T00:00:00Z",
        "ends_at": "2026-12-08T00:00:00Z",
        "line_ids": [network.line_id],
        **changes,
    }


def delay(trip_id: str, minutes: int = 10, **changes) -> dict:
    return {
        "type": "delay",
        "description": "Signal failure.",
        "starts_at": "2026-12-07T09:00:00Z",
        "trip_ids": [trip_id],
        "delay_minutes": minutes,
        "delay_from_sequence": 1,
        **changes,
    }


def register(client, headers, body, key: str | None = None):
    headers = {**headers, "Idempotency-Key": key} if key else headers
    return client.post(DISRUPTIONS, json=body, headers=headers)


def writer(connection, clock) -> DisruptionWriter:
    trips, outbox = ScheduleRepository(connection), Outbox(connection)
    repository = DisruptionRepository(connection, lock_timeout_ms=RACE_LOCK_TIMEOUT_MS)
    audit = AuditLog(connection, core_api.TEST_ACTOR)
    return DisruptionWriter(repository, trips, clock, TripPlanner(trips, outbox), outbox, audit)


def network_service(connection, clock) -> NetworkService:
    outbox = Outbox(connection)
    planner = TripPlanner(ScheduleRepository(connection), outbox)
    repository = NetworkRepository(connection, lock_timeout_ms=RACE_LOCK_TIMEOUT_MS)
    audit = AuditLog(connection, core_api.TEST_ACTOR)
    return NetworkService(repository, clock, outbox, planner, audit)


def at(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# FR-DIS-01: register and preview ------------------------------------------------------------------


def test_fr_dis_01_register_planned_diversion(client, owner, staff, network):
    response = register(client, staff, diversion(network))

    assert response.status_code == 201, response.json
    body = response.json
    assert contracts.validate_response(DISRUPTIONS, "post", 201, body) == []
    covered = sorted(network.trips[departure] for departure in ("07:15", "10:00", "15:00"))
    assert (body["status"], body["line_ids"], body["stop_ids"]) == (
        "planned", [network.line_id], [network.santos]
    )
    assert sorted(body["trip_ids"]) == covered
    assert body["updated_at"] == "2026-12-01T09:30:00Z"
    for departure in ("07:15", "10:00", "15:00"):
        assert stop_row(owner, network.trips[departure], 1)[2:] == (True, network.cais)
    assert stop_row(owner, network.trips["21:00"], 1)[2:] == (False, None)


def test_fr_dis_01_preview_writes_nothing(client, owner, staff, network):
    before = state(owner)

    response = client.post(PREVIEW, json=diversion(network), headers=staff)

    assert response.status_code == 200, response.json
    assert contracts.validate_response(PREVIEW, "post", 200, response.json) == []
    assert state(owner) == before
    registered = register(client, staff, diversion(network)).json
    assert response.json == {
        "line_ids": registered["line_ids"],
        "stop_ids": registered["stop_ids"],
        "trip_ids": sorted(registered["trip_ids"]),
    }


def test_fr_dis_01_invalid_scope_writes_nothing(client, owner, staff, network):
    before = state(owner)

    response = register(client, staff, diversion(network, stops=[{"stop_id": network.cais}]))

    assert_error(response, 422, "INVALID_DISRUPTION_SCOPE")
    assert contracts.validate_response(DISRUPTIONS, "post", 422, response.json) == []
    assert state(owner) == before


# FR-DIS-06, FR-INF-07: effects on trips and their events ----------------------------------------


def test_fr_dis_06_registration_writes_disruption_and_trip_events(client, owner, staff, network):
    response = register(client, staff, line_cancellation(network))

    assert response.status_code == 201, response.json
    disruption_id = response.json["disruption_id"]
    assert set(statuses(owner).values()) == {"cancelled"}
    cancelled = events(owner, "core.trip.cancelled")
    assert sorted(event["data"]["trip_id"] for event in cancelled) == sorted(
        network.trips.values()
    )
    for event in cancelled:
        assert event["data"]["cause_disruption_id"] == disruption_id
        assert event["correlation_id"] == CORRELATION_ID
        assert contracts.errors(event_schema("core.trip.cancelled"), event) == []
    [registered] = events(owner, "core.disruption.registered")
    assert contracts.errors(event_schema("core.disruption.registered"), registered) == []
    assert registered["data"] == response.json


def test_fr_inf_07_cancelled_trip_in_departures_and_trip_read(client, staff, network):
    trip_id = network.trips["10:00"]
    body = line_cancellation(network, line_ids=[], trip_ids=[trip_id])
    assert register(client, staff, body).status_code == 201

    trip = client.get(f"/api/v1/trips/{trip_id}")
    departures = client.get(
        f"/api/v1/stops/{network.santos}/departures", query_string={"from": "2026-12-07T00:00:00Z"}
    )

    assert trip.json["status"] == "cancelled"
    by_trip = {item["trip_id"]: item["status"] for item in departures.json["items"]}
    assert by_trip == {
        network.trips["07:15"]: "scheduled",
        trip_id: "cancelled",
        network.trips["15:00"]: "scheduled",
        network.trips["21:00"]: "scheduled",
    }


# NFR-COM-06, TD-009: idempotent registration ------------------------------------------------------


def test_nfr_com_06_retried_registration_returns_first_result(client, owner, staff, network):
    trip_id = network.trips["10:00"]
    key = str(uuid.uuid4())

    first = register(client, staff, delay(trip_id), key)
    second = register(client, staff, delay(trip_id), key)

    assert (first.status_code, second.status_code) == (201, 201)
    assert second.json == first.json
    assert count(owner, "disruptions") == 1
    scheduled, expected, *_ = stop_row(owner, trip_id, 1)
    assert expected - scheduled == timedelta(minutes=10)  # applied once
    assert len(events(owner, "core.disruption.registered")) == 1
    assert len(events(owner, "core.trip.delayed")) == 1


def test_nfr_com_06_key_reused_for_other_body_409(client, owner, staff, network):
    key = str(uuid.uuid4())
    assert register(client, staff, delay(network.trips["10:00"]), key).status_code == 201
    before = state(owner)

    response = register(client, staff, delay(network.trips["10:00"], minutes=20), key)

    assert_error(response, 409, "IDEMPOTENCY_CONFLICT")
    assert contracts.validate_response(DISRUPTIONS, "post", 409, response.json) == []
    assert state(owner) == before


def test_nfr_com_06_concurrent_same_key_one_disruption(core_db, owner, clock, network):
    draft = DisruptionInput(
        type="delay", description="Signal failure.", starts_at=at("2026-12-07T09:00:00Z"),
        trip_ids=(uuid.UUID(network.trips["10:00"]),), delay_minutes=10, delay_from_sequence=1,
    )
    results = []

    def send(service):
        results.append(service.register(draft, "same-key", "same-hash", CORRELATION_ID))

    outcomes = core_api.race(
        core_db, owner, lambda connection: writer(connection, clock), send, send
    )

    assert outcomes == ("ok", "ok")
    assert results[0]["disruption_id"] == results[1]["disruption_id"]
    assert count(owner, "disruptions") == 1
    assert len(events(owner, "core.disruption.registered")) == 1
    assert len(events(owner, "core.trip.delayed")) == 1


# FR-DIS-05, TD-008: alternative stops and lock order ---------------------------------------------


def test_fr_dis_05_deactivated_alternative_stop_rejected(client, owner, staff, network):
    assert client.post(f"{STOPS}/{network.cais}/deactivation", headers=staff).status_code == 200
    before = state(owner)

    response = register(client, staff, diversion(network))

    assert_error(response, 422, "INVALID_DISRUPTION_SCOPE")
    assert state(owner) == before


@pytest.mark.parametrize("winner", ["diversion-first", "deactivation-first"])
def test_fr_dis_05_diversion_races_stop_deactivation(core_db, owner, clock, network, winner):
    draft = DisruptionInput(
        type="diversion", description="Santos is not served.",
        starts_at=at("2026-12-07T06:00:00Z"), ends_at=at("2026-12-07T20:00:00Z"),
        line_ids=(uuid.UUID(network.line_id),),
        stops=((uuid.UUID(network.santos), uuid.UUID(network.cais)),),
    )
    cais = uuid.UUID(network.cais)

    def services(connection):
        return writer(connection, clock), network_service(connection, clock)

    def divert(both):
        both[0].register(draft, None, None, CORRELATION_ID)

    def deactivate(both):
        both[1].deactivate_stop(cais, CORRELATION_ID)

    if winner == "diversion-first":
        assert core_api.race(core_db, owner, services, divert, deactivate) == ("ok", "StopInUse")
        assert count(owner, "disruptions") == 1
        assert owner.execute("SELECT status FROM stops WHERE id = %s", (cais,)).fetchone()[0] == (
            "active"
        )
    else:
        assert core_api.race(core_db, owner, services, deactivate, divert) == (
            "ok", "InvalidScope"
        )
        assert count(owner, "disruptions") == 0


def test_nfr_com_06_concurrent_delays_add_or_conflict(core_db, owner, clock, network):
    trip_id = network.trips["10:00"]

    def delayed(minutes):
        draft = DisruptionInput(
            type="delay", description="Signal failure.", starts_at=at("2026-12-07T09:00:00Z"),
            trip_ids=(uuid.UUID(trip_id),), delay_minutes=minutes, delay_from_sequence=1,
        )
        return lambda service: service.register(draft, None, None, CORRELATION_ID)

    # With the race's long lock wait both commit, one after the other; in production a wait past
    # the lock timeout answers 409 instead (test_nfr_com_06_lock_wait_answers_409).
    outcomes = core_api.race(
        core_db, owner, lambda connection: writer(connection, clock), delayed(5), delayed(7)
    )

    assert outcomes == ("ok", "ok")
    scheduled, expected, *_ = stop_row(owner, trip_id, 1)
    assert expected - scheduled == timedelta(minutes=12)
    assert len(events(owner, "core.trip.delayed")) == 2


def test_nfr_com_06_lock_wait_answers_409(client, core_db, owner, staff, network):
    before = state(owner)

    # The line lock is held before the request starts, so the request waits for it on every run.
    with core_db.connect_owner() as holder:
        holder.execute("SELECT 1 FROM lines WHERE id = %s FOR UPDATE", (network.line_id,))
        response = register(client, staff, line_cancellation(network))
        holder.rollback()

    assert_error(response, 409, "CONCURRENT_CHANGE")
    assert contracts.validate_response(DISRUPTIONS, "post", 409, response.json) == []
    assert state(owner) == before


# NFR-REL-02: outbox and broker ------------------------------------------------------------------


def test_nfr_rel_02_outbox_failure_stores_nothing(client, owner, staff, network):
    before = state(owner)
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = register(client, staff, line_cancellation(network))

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert state(owner) == before


def test_nfr_rel_02_broker_down_registration_succeeds(
    client, owner, staff, network, monkeypatch
):
    # Core's request path never touches the broker: the relay (FEAT-CORE-07) publishes later.
    monkeypatch.setenv("RABBITMQ_URL", "amqp://metro:unused@127.0.0.1:1/")

    response = register(client, staff, line_cancellation(network))

    assert response.status_code == 201, response.json
    waiting = owner.execute(
        "SELECT event_type, count(*) FROM outbox_events WHERE published_at IS NULL"
        " AND event_type IN ('core.disruption.registered', 'core.trip.cancelled')"
        " GROUP BY event_type ORDER BY event_type"
    ).fetchall()
    assert waiting == [("core.disruption.registered", 1), ("core.trip.cancelled", 4)]


# FR-DIS-04, NFR-PRF-01: registration at nominal volume -----------------------------------------


def test_fr_dis_04_long_cancellation_within_statement_timeout(database_factory, clock):
    """An open-ended cancellation of one line of the nominal volume (90 days, 55 departures a
    day) covers about 4,600 trips. Every statement must stay inside core's 150 ms statement timeout,
    which would answer 503 (design risk of add-disruption-management). The time is printed for
    review.md; it is not asserted, so the test does not depend on the runner's speed."""
    core_db = database_factory("core")
    with core_db.connect_owner(autocommit=True) as owner:
        owner.execute(volume.nominal_sql(NOMINAL_START))
        # Covered: the line's trips from the window's start that are not withdrawn. Those the
        # seed already cancelled are linked but write no event, as their state does not change.
        line_id, covered, scheduled = owner.execute(
            "SELECT lines.id::text, count(trips.id),"
            " count(trips.id) FILTER (WHERE trips.status = 'scheduled') FROM lines"
            " JOIN trips ON trips.line_id = lines.id AND trips.status <> 'withdrawn'"
            " AND trips.service_day >= DATE '2026-12-07'"
            " WHERE lines.code = 'N1' GROUP BY lines.id"
        ).fetchone()
        owner.execute("ANALYZE")
        app = create_app(database_url=core_db.app_url, clock=clock)
        token = app.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", clock())
        body = {
            "type": "cancellation",
            "description": "Line N1 does not run until further notice.",
            "starts_at": "2026-12-07T00:00:00Z",
            "line_ids": [line_id],
        }

        started = time.perf_counter()
        response = app.test_client().post(
            DISRUPTIONS, json=body, headers={"Authorization": f"Bearer {token}"}
        )
        elapsed = time.perf_counter() - started

        assert response.status_code == 201, response.json
        assert len(response.json["trip_ids"]) == covered
        cancelled = owner.execute(
            "SELECT count(*) FROM outbox_events WHERE event_type = 'core.trip.cancelled'"
        ).fetchone()[0]
        assert cancelled == scheduled
    print(f"\nRegistration covering {covered} trips ({scheduled} cancelled now) took"
          f" {elapsed * 1000:.0f} ms.")


# FR-DIS-02: update ----------------------------------------------------------------------------


def patch(client, headers, disruption_id, body):
    return client.patch(f"{DISRUPTIONS}/{disruption_id}", json=body, headers=headers)


def registered(client, headers, body) -> str:
    response = register(client, headers, body)
    assert response.status_code == 201, response.json
    return response.json["disruption_id"]


def added_events(before: list[dict], owner) -> list[dict]:
    known = {event["event_id"] for event in before}
    return [event for event in events(owner) if event["event_id"] not in known]


def test_fr_dis_02_delay_update_replaces_minutes(client, owner, staff, network):
    trip_id = network.trips["10:00"]
    disruption_id = registered(client, staff, delay(trip_id))
    before = events(owner)

    response = patch(client, staff, disruption_id, {"delay_minutes": 15})

    assert response.status_code == 200, response.json
    assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}", "patch", 200,
                                       response.json) == []
    assert response.json["delay_minutes"] == 15
    for sequence in (1, 2, 3):
        scheduled, expected, *_ = stop_row(owner, trip_id, sequence)
        assert expected - scheduled == timedelta(minutes=15)  # replaced, not 25
    added = added_events(before, owner)
    assert [event["event_type"] for event in added] == [
        "core.disruption.updated", "core.trip.delayed"
    ]
    for event in added:
        assert contracts.errors(event_schema(event["event_type"]), event) == []
    assert added[1]["data"]["cause_disruption_id"] == disruption_id


def test_fr_dis_02_shortened_cancellation_reinstates_trips(client, owner, staff, network):
    disruption_id = registered(client, staff, line_cancellation(network))
    before = events(owner)

    response = patch(client, staff, disruption_id, {"ends_at": "2026-12-07T12:00:00Z"})

    assert response.status_code == 200, response.json
    state_now = statuses(owner)
    assert [state_now[network.trips[departure]] for departure in DEPARTURES] == [
        "cancelled", "cancelled", "scheduled", "scheduled"
    ]
    reinstated = [event for event in added_events(before, owner)
                  if event["event_type"] == "core.trip.reinstated"]
    assert sorted(event["data"]["trip_id"] for event in reinstated) == sorted(
        [network.trips["15:00"], network.trips["21:00"]]
    )
    assert {event["data"]["cause_disruption_id"] for event in reinstated} == {disruption_id}
    # Rows are never removed: the disruption keeps every trip it ever affected (TD-006).
    assert sorted(response.json["trip_ids"]) == sorted(network.trips.values())


def test_fr_dis_02_extended_cancellation_links_trips(client, owner, staff, network):
    body = line_cancellation(network, ends_at="2026-12-07T12:00:00Z")
    disruption_id = registered(client, staff, body)

    response = patch(client, staff, disruption_id, {"ends_at": None})

    assert response.status_code == 200, response.json
    assert sorted(response.json["trip_ids"]) == sorted(network.trips.values())
    assert set(statuses(owner).values()) == {"cancelled"}


def test_fr_dis_02_description_only_writes_one_event(client, owner, staff, network):
    disruption_id = registered(client, staff, diversion(network))
    trips_before, before = state(owner)[4:6], events(owner)

    response = patch(client, staff, disruption_id, {"description": "Santos closed; use Cais."})

    assert response.status_code == 200, response.json
    assert response.json["description"] == "Santos closed; use Cais."
    assert state(owner)[4:6] == trips_before
    assert [event["event_type"] for event in added_events(before, owner)] == [
        "core.disruption.updated"
    ]
    # The same value again changes nothing, so nothing is written (TD-007).
    unchanged = state(owner)
    assert patch(client, staff, disruption_id, {"description": "Santos closed; use Cais."}
                 ).status_code == 200
    assert state(owner) == unchanged


def test_fr_dis_02_delay_minutes_on_cancellation_422(client, owner, staff, network):
    disruption_id = registered(client, staff, line_cancellation(network))
    before = state(owner)

    for body in ({"delay_minutes": 5}, {"ends_at": "2026-12-07T00:00:00Z"}):
        response = patch(client, staff, disruption_id, body)

        assert_error(response, 422, "INVALID_DISRUPTION_SCOPE")
        assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}", "patch", 422,
                                           response.json) == []
    assert state(owner) == before


@pytest.mark.parametrize("closed", ["resolved_at", "withdrawn_at"])
def test_fr_dis_02_update_closed_disruption_422(client, owner, staff, network, closed):
    disruption_id = registered(client, staff, line_cancellation(network))
    owner.execute(f"UPDATE disruptions SET {closed} = %s WHERE id = %s", (NOW, disruption_id))
    before = state(owner)

    response = patch(client, staff, disruption_id, {"description": "Changed."})

    assert_error(response, 422, "DISRUPTION_CLOSED")
    assert state(owner) == before


def test_fr_dis_02_update_unknown_404(client, staff):
    response = patch(client, staff, uuid.uuid4(), {"description": "Changed."})

    assert_error(response, 404, "DISRUPTION_NOT_FOUND")
    assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}", "patch", 404,
                                       response.json) == []
    assert_error(patch(client, staff, "not-a-uuid", {"description": "x"}), 400,
                 "VALIDATION_ERROR")


def test_nfr_sec_01_passenger_cannot_update_disruption(client, owner, token, staff, network):
    disruption_id = registered(client, staff, line_cancellation(network))
    before = state(owner)

    assert_error(patch(client, token("passenger"), disruption_id, {"description": "x"}), 403,
                 "FORBIDDEN")
    assert_error(patch(client, {}, disruption_id, {"description": "x"}), 401,
                 "AUTHENTICATION_REQUIRED")
    assert state(owner) == before


# FR-DIS-02, FR-HIS-01: resolve and withdraw -------------------------------------------------------


def resolve(client, headers, disruption_id):
    return client.post(f"{DISRUPTIONS}/{disruption_id}/resolution", headers=headers)


def withdraw(client, headers, disruption_id):
    return client.post(f"{DISRUPTIONS}/{disruption_id}/withdrawal", headers=headers)


def move_to(clock, instant: str) -> None:
    clock.advance((at(instant) - clock()).total_seconds())


def test_fr_dis_02_resolve_delay_restores_later_stops(client, owner, token, staff, network, clock):
    # The 10:00 trip serves its stops at 10:00, 10:10 and 10:20; delayed by 10 minutes.
    trip_id = network.trips["10:00"]
    disruption_id = registered(client, staff, delay(trip_id))
    move_to(clock, "2026-12-07T10:15:00Z")
    before = events(owner)

    response = resolve(client, token("staff"), disruption_id)

    assert response.status_code == 200, response.json
    assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}/resolution", "post",
                                       200, response.json) == []
    assert (response.json["status"], response.json["resolved_at"]) == (
        "resolved", "2026-12-07T10:15:00Z"
    )
    late = [stop_row(owner, trip_id, sequence)[1] - stop_row(owner, trip_id, sequence)[0]
            for sequence in (1, 2, 3)]
    # Served at 10:10 (passed) and scheduled before the resolution: late; scheduled at 10:20,
    # after it: on time again.
    assert late == [timedelta(minutes=10), timedelta(minutes=10), timedelta(0)]
    added = added_events(before, owner)
    assert [event["event_type"] for event in added] == [
        "core.disruption.resolved", "core.trip.delayed"
    ]
    for event in added:
        assert contracts.errors(event_schema(event["event_type"]), event) == []


def test_fr_his_01_resolved_disruption_is_timetable_notice(client, token, staff, network, clock):
    disruption_id = registered(client, staff, diversion(network))
    move_to(clock, "2026-12-07T12:00:00Z")
    assert resolve(client, token("staff"), disruption_id).status_code == 200

    table = client.get(f"/api/v1/lines/{network.line_id}/timetable",
                       query_string={"date": "2026-12-07"})

    assert table.status_code == 200, table.json
    notices = {notice["disruption_id"]: notice["status"] for notice in table.json["notices"]}
    assert notices == {disruption_id: "resolved"}


def test_fr_his_01_resolve_after_trips_ran_changes_nothing(
    client, owner, token, staff, network, clock
):
    disruption_id = registered(client, staff, diversion(network))
    move_to(clock, "2026-12-08T00:00:00Z")  # every trip of the day has finished
    trips_before, before = state(owner)[4:6], events(owner)

    response = resolve(client, token("staff"), disruption_id)

    assert response.status_code == 200, response.json
    assert response.json["status"] == "resolved"
    assert state(owner)[4:6] == trips_before
    assert [event["event_type"] for event in added_events(before, owner)] == [
        "core.disruption.resolved"
    ]


def test_fr_dis_02_withdraw_cancellation_follows_current_line(client, owner, staff, network):
    disruption_id = registered(client, staff, line_cancellation(network))
    marques = new_stop(client, staff, "Marquês de Pombal")
    stops = [network.santos, network.rato, network.saldanha, marques]
    edited = client.patch(f"/api/v1/admin/lines/{network.line_id}", headers=staff, json={
        "stops": [{"stop_id": stop, "travel_minutes": minutes}
                  for stop, minutes in zip(stops, [0, 10, 20, 30])],
    })
    assert edited.status_code == 200, edited.json
    before = events(owner)

    response = withdraw(client, staff, disruption_id)

    assert response.status_code == 200, response.json
    assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}/withdrawal", "post",
                                       200, response.json) == []
    assert response.json["status"] == "withdrawn"
    assert trips_by_departure(owner) == network.trips  # the same trip ids
    assert set(statuses(owner).values()) == {"scheduled"}
    for trip_id in network.trips.values():
        served = owner.execute(
            "SELECT stop_id::text FROM trip_stop_times WHERE trip_id = %s ORDER BY sequence",
            (trip_id,),
        ).fetchall()
        assert [row[0] for row in served] == stops
    reinstated = [event for event in added_events(before, owner)
                  if event["event_type"] == "core.trip.reinstated"]
    assert len(reinstated) == 4
    assert {event["data"]["cause_disruption_id"] for event in reinstated} == {disruption_id}


def test_fr_dis_06_withdrawn_delay_writes_delayed_snapshot(client, owner, staff, network):
    trip_id = network.trips["10:00"]
    disruption_id = registered(client, staff, delay(trip_id))
    before = events(owner)

    assert withdraw(client, staff, disruption_id).status_code == 200

    added = added_events(before, owner)
    assert [event["event_type"] for event in added] == [
        "core.disruption.withdrawn", "core.trip.delayed"
    ]
    for event in added:
        assert contracts.errors(event_schema(event["event_type"]), event) == []
    snapshot = added[1]["data"]
    assert snapshot["cause_disruption_id"] == disruption_id
    assert all(stop["expected_at"] == stop["scheduled_at"] for stop in snapshot["stops"])


@pytest.mark.parametrize("first", [resolve, withdraw])
def test_fr_dis_02_repeated_resolution_or_withdrawal_422(client, owner, staff, network, first):
    disruption_id = registered(client, staff, line_cancellation(network))
    assert first(client, staff, disruption_id).status_code == 200
    before = state(owner)

    for repeat in (resolve, withdraw):
        response = repeat(client, staff, disruption_id)

        assert_error(response, 422, "DISRUPTION_CLOSED")
    assert state(owner) == before


def test_fr_dis_02_resolve_or_withdraw_unknown_404(client, staff):
    for action, path in ((resolve, "resolution"), (withdraw, "withdrawal")):
        response = action(client, staff, uuid.uuid4())

        assert_error(response, 404, "DISRUPTION_NOT_FOUND")
        assert contracts.validate_response(f"{DISRUPTIONS}/{{disruption_id}}/{path}", "post",
                                           404, response.json) == []


def test_nfr_sec_01_passenger_cannot_resolve_or_withdraw(client, owner, token, staff, network):
    disruption_id = registered(client, staff, line_cancellation(network))
    before = state(owner)

    for action in (resolve, withdraw):
        assert_error(action(client, token("passenger"), disruption_id), 403, "FORBIDDEN")
        assert_error(action(client, {}, disruption_id), 401, "AUTHENTICATION_REQUIRED")
    assert state(owner) == before


# FR-DIS-02, FR-HIS-02: the staff list and read (TD-012 to TD-015) --------------------------------

READ = f"{DISRUPTIONS}/{{disruption_id}}"
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"


def stored(client, token, clock, body, *, resolved=None, withdrawn=None) -> str:
    """Register at the clock's instant, then resolve or withdraw at the instant given. Each request
    takes a token issued at its own instant, as the clock moves both ways between them."""
    disruption_id = registered(client, token("staff"), body)
    for instant, close in ((resolved, resolve), (withdrawn, withdraw)):
        if instant is not None:
            registered_at = clock()
            move_to(clock, instant)
            response = close(client, token("staff"), disruption_id)
            assert response.status_code == 200, response.json
            move_to(clock, registered_at.isoformat())
    return disruption_id


def cancellation(network: Network, starts_at: str, ends_at: str | None = None) -> dict:
    return line_cancellation(network, starts_at=starts_at, ends_at=ends_at)


def staff_list(client, token, **query) -> dict:
    response = client.get(DISRUPTIONS, query_string=query, headers=token("staff"))
    assert response.status_code == 200, response.json
    assert contracts.validate_response(DISRUPTIONS, "get", 200, response.json) == []
    return response.json


def listed(client, token, **query) -> dict[str, str]:
    """disruption_id -> status of every item on the first page."""
    page = staff_list(client, token, **query)
    return {item["disruption_id"]: item["status"] for item in page["items"]}


def test_fr_dis_02_staff_list_every_status(client, token, network, clock):
    planned = stored(client, token, clock, cancellation(network, "2026-12-08T00:00:00Z"))
    active = stored(client, token, clock, cancellation(network, "2026-12-07T06:00:00Z"))
    resolved = stored(client, token, clock, cancellation(network, "2026-12-07T05:00:00Z"),
                      resolved="2026-12-07T10:00:00Z")
    withdrawn = stored(client, token, clock, cancellation(network, "2026-12-07T04:00:00Z"),
                       withdrawn="2026-12-05T10:00:00Z")
    move_to(clock, "2026-12-07T12:00:00Z")

    page = staff_list(client, token)

    assert [(item["disruption_id"], item["status"]) for item in page["items"]] == [
        (planned, "planned"), (active, "active"), (resolved, "resolved"), (withdrawn, "withdrawn"),
    ]
    assert page["next_cursor"] is None


def test_fr_dis_02_staff_list_status_filter(client, token, network, clock):
    expected = {
        stored(client, token, clock, cancellation(network, "2026-12-08T00:00:00Z")): "planned",
        stored(client, token, clock, cancellation(network, "2026-12-07T06:00:00Z")): "active",
        stored(client, token, clock, cancellation(network, "2026-12-07T05:00:00Z"),
               resolved="2026-12-07T10:00:00Z"): "resolved",
        stored(client, token, clock, cancellation(network, "2026-12-07T04:00:00Z"),
               withdrawn="2026-12-05T10:00:00Z"): "withdrawn",
        # The window ended without any staff action.
        stored(client, token, clock, cancellation(
            network, "2026-12-06T08:00:00Z", "2026-12-06T09:00:00Z")): "resolved",
        # TD-014's boundary instants: now equal to starts_at, now equal to ends_at.
        stored(client, token, clock, cancellation(
            network, "2026-12-07T12:00:00Z", "2026-12-07T13:00:00Z")): "active",
        stored(client, token, clock, cancellation(
            network, "2026-12-07T11:00:00Z", "2026-12-07T12:00:00Z")): "resolved",
    }
    move_to(clock, "2026-12-07T12:00:00Z")

    assert listed(client, token) == expected
    for status in ("planned", "active", "resolved", "withdrawn"):
        found = listed(client, token, status=status)
        assert found == {key: value for key, value in expected.items() if value == status}, status


def test_fr_dis_02_period_excludes_resolved_early_open_ended(client, token, network, clock):
    disruption_id = stored(client, token, clock, cancellation(network, "2026-12-01T08:00:00Z"),
                           resolved="2026-12-03T10:00:00Z")

    assert disruption_id in listed(
        client, token, **{"from": "2026-12-02T00:00:00Z", "until": "2026-12-03T00:00:00Z"})
    assert disruption_id not in listed(
        client, token, **{"from": "2026-12-05T00:00:00Z", "until": "2026-12-06T00:00:00Z"})
    # A missing bound leaves that side open.
    assert disruption_id in listed(client, token, until="2026-12-01T08:00:01Z")
    assert disruption_id not in listed(client, token, **{"from": "2026-12-03T10:00:00Z"})


def test_fr_dis_02_withdrawn_listed_until_withdrawal(client, token, network, clock):
    disruption_id = stored(client, token, clock, diversion(network),
                           withdrawn="2026-12-07T09:00:00Z")

    found = listed(client, token, **{"from": "2026-12-07T08:00:00Z",
                                     "until": "2026-12-07T09:30:00Z"})
    assert found == {disruption_id: "withdrawn"}
    assert listed(client, token, **{"from": "2026-12-07T12:00:00Z",
                                    "until": "2026-12-07T14:00:00Z"}) == {}


def test_fr_dis_02_withdrawn_before_start_listed_at_start(client, token, network, clock):
    disruption_id = stored(
        client, token, clock, cancellation(network, "2026-12-10T14:00:00Z", "2026-12-10T16:00:00Z"),
        withdrawn="2026-12-08T09:00:00Z",
    )

    found = listed(client, token, **{"from": "2026-12-10T00:00:00Z",
                                     "until": "2026-12-11T00:00:00Z"})
    assert found == {disruption_id: "withdrawn"}
    assert listed(client, token, **{"from": "2026-12-08T00:00:00Z",
                                    "until": "2026-12-09T00:00:00Z"}) == {}


def test_fr_dis_02_period_bounds_half_open(client, token, network, clock):
    ended = stored(client, token, clock,
                   cancellation(network, "2026-12-07T07:00:00Z", "2026-12-07T08:00:00Z"))
    later = stored(client, token, clock,
                   cancellation(network, "2026-12-07T10:00:00Z", "2026-12-07T11:00:00Z"))
    starting = stored(client, token, clock,
                      cancellation(network, "2026-12-07T08:00:00Z", "2026-12-07T08:30:00Z"))

    found = listed(client, token, **{"from": "2026-12-07T08:00:00Z",
                                     "until": "2026-12-07T10:00:00Z"})

    assert set(found) == {starting}
    assert {ended, later}.isdisjoint(found)


def test_fr_dis_02_staff_list_line_filter(client, token, network, clock, staff):
    line_15e = new_line(client, staff, [network.santos, network.cais])
    of_line_3 = {
        stored(client, token, clock, line_cancellation(network)),
        stored(client, token, clock, diversion(network)),
    }
    stored(client, token, clock, line_cancellation(network, line_ids=[line_15e]))

    assert set(listed(client, token, line_id=network.line_id)) == of_line_3


def test_fr_dis_02_staff_list_stop_filter(client, token, network, clock, staff):
    line_28 = new_line(client, staff, [network.rato, network.cais], code="28", name="Rato - Cais")
    at_santos = stored(client, token, clock, diversion(network))
    stored(client, token, clock, diversion(
        network, stops=[{"stop_id": network.rato, "alternative_stop_id": None}]))
    line_3 = stored(client, token, clock, line_cancellation(network))
    stored(client, token, clock, line_cancellation(network, line_ids=[line_28]))

    assert set(listed(client, token, stop_id=network.santos)) == {at_santos, line_3}
    # With the line filter both must match.
    assert set(listed(client, token, stop_id=network.santos, line_id=line_28)) == set()


def test_fr_dis_02_pages_stable_while_disruptions_change(client, token, network, clock):
    starts = ["2026-12-07T06:00:00Z", "2026-12-07T08:00:00Z", "2026-12-07T08:00:00Z",
              "2026-12-07T10:00:00Z", "2026-12-07T12:00:00Z"]
    ids = [stored(client, token, clock, cancellation(network, start, "2026-12-07T23:00:00Z"))
           for start in starts]
    order = [disruption_id for _, disruption_id in sorted(
        zip(starts, ids), key=lambda pair: (pair[0], uuid.UUID(pair[1])), reverse=True)]
    move_to(clock, "2026-12-07T13:00:00Z")

    first = staff_list(client, token, limit=2)
    # Between pages, staff resolve a disruption on a later page and edit one already read.
    assert resolve(client, token("staff"), order[3]).status_code == 200
    assert patch(client, token("staff"), order[0], {"description": "Edited."}).status_code == 200
    second = staff_list(client, token, limit=2, cursor=first["next_cursor"])
    assert patch(client, token("staff"), order[4], {"description": "Edited."}).status_code == 200
    third = staff_list(client, token, limit=2, cursor=second["next_cursor"])

    pages = [first, second, third]
    assert [[item["disruption_id"] for item in page["items"]] for page in pages] == [
        order[0:2], order[2:4], order[4:5]
    ]
    assert first["next_cursor"] and second["next_cursor"]
    assert third["next_cursor"] is None


def test_fr_dis_02_period_on_clocks_going_back(client, token, network, clock):
    # The Lisbon day 2026-10-25 lasts 25 hours, from 2026-10-24T23:00Z to 2026-10-26T00:00Z;
    # 00:30Z and 01:30Z are both 01:30 local time.
    first = stored(client, token, clock, diversion(
        network, starts_at="2026-10-25T00:30:00Z", ends_at="2026-10-25T02:00:00Z"))
    second = stored(client, token, clock, diversion(
        network, starts_at="2026-10-25T01:30:00Z", ends_at="2026-10-25T03:00:00Z"))
    late = stored(client, token, clock, delay(
        network.trips["21:00"], starts_at="2026-10-25T23:30:00Z"))
    ended = stored(client, token, clock,
                   cancellation(network, "2026-10-24T20:00:00Z", "2026-10-24T23:00:00Z"))

    page = staff_list(client, token, **{"from": "2026-10-24T23:00:00Z",
                                        "until": "2026-10-26T00:00:00Z"})

    found = [item["disruption_id"] for item in page["items"]]
    assert found == [late, second, first]
    assert ended not in found


def test_fr_dis_02_disruption_crossing_midnight_in_both_days(client, token, network, clock):
    disruption_id = stored(client, token, clock,
                           cancellation(network, "2026-12-18T23:30:00Z", "2026-12-19T01:00:00Z"))

    for day in ("2026-12-18", "2026-12-19"):
        following = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        found = listed(client, token, **{"from": f"{day}T00:00:00Z",
                                         "until": f"{following}T00:00:00Z"})
        assert set(found) == {disruption_id}, day


def test_fr_dis_02_staff_list_passenger_403_anonymous_401(client, token):
    response = client.get(DISRUPTIONS, headers=token("passenger"))
    assert_error(response, 403, "FORBIDDEN")
    assert contracts.validate_response(DISRUPTIONS, "get", 403, response.json) == []

    response = client.get(DISRUPTIONS)
    assert_error(response, 401, "AUTHENTICATION_REQUIRED")
    assert contracts.validate_response(DISRUPTIONS, "get", 401, response.json) == []


def test_fr_dis_02_staff_list_reversed_period_400(client, token):
    for until in ("2026-12-07T00:00:00Z", "2026-12-08T00:00:00Z"):
        response = client.get(DISRUPTIONS, headers=token("staff"), query_string={
            "from": "2026-12-08T00:00:00Z", "until": until,
        })
        assert_error(response, 400, "VALIDATION_ERROR")
        assert contracts.validate_response(DISRUPTIONS, "get", 400, response.json) == []


def test_fr_dis_02_staff_list_database_down_503(clock, token):
    client = create_app(database_url=UNREACHABLE, clock=clock).test_client()

    response = client.get(DISRUPTIONS, headers=token("staff"))

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(DISRUPTIONS, "get", 503, response.json) == []


def test_fr_dis_02_staff_read_withdrawn_disruption(client, owner, token, network, clock):
    disruption_id = stored(client, token, clock, line_cancellation(network),
                           withdrawn="2026-12-03T10:00:00Z")

    response = client.get(f"{DISRUPTIONS}/{disruption_id}", headers=token("staff"))

    assert response.status_code == 200, response.json
    assert contracts.validate_response(READ, "get", 200, response.json) == []
    assert response.json["status"] == "withdrawn"
    assert response.json["withdrawn_at"] == "2026-12-03T10:00:00Z"
    assert sorted(response.json["trip_ids"]) == sorted(network.trips.values())
    assert statuses(owner) == {trip_id: "scheduled" for trip_id in network.trips.values()}


def test_fr_dis_02_staff_read_unknown_404(client, token):
    response = client.get(f"{DISRUPTIONS}/{uuid.uuid4()}", headers=token("staff"))

    assert_error(response, 404, "DISRUPTION_NOT_FOUND")
    assert contracts.validate_response(READ, "get", 404, response.json) == []


def test_fr_dis_02_staff_read_malformed_id_400(client, token):
    response = client.get(f"{DISRUPTIONS}/not-a-uuid", headers=token("staff"))

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(READ, "get", 400, response.json) == []


def test_fr_dis_02_staff_read_passenger_403_anonymous_401(client, token, network, clock):
    path = f"{DISRUPTIONS}/{stored(client, token, clock, line_cancellation(network))}"

    response = client.get(path, headers=token("passenger"))
    assert_error(response, 403, "FORBIDDEN")
    assert contracts.validate_response(READ, "get", 403, response.json) == []

    response = client.get(path)
    assert_error(response, 401, "AUTHENTICATION_REQUIRED")
    assert contracts.validate_response(READ, "get", 401, response.json) == []
