"""Failure and recovery of the event path on the deployed Compose stack, with real containers.

Each test seeds its own line, stops or restarts containers with `docker compose`, and observes the
outcome through the public APIs behind the web proxy. Skipped unless a disposable stack is
configured (`make test-system`).

Change: verify-broker-failure-recovery TD-001 to TD-006.

Requirements: NFR-TST-06, NFR-TST-02, NFR-REL-02, NFR-AVL-04, NFR-AVL-02.
"""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from infra.demo.client import ApiClient, ApiError, sign_in
from testsupport.system import (
    EVENT_DEADLINE,
    LISBON,
    Compose,
    Passenger,
    create_ticket_type,
    disruption_notifications,
    register_disruption,
    wait_for_healthy_stack,
    wait_until,
)

pytestmark = pytest.mark.system

NOTIFICATION_QUEUE = "notification.core-events.v1"


def notification_queue(compose: Compose) -> int:
    return compose.queue_messages().get(NOTIFICATION_QUEUE, 0)


def wait_for_drained_queue(compose: Compose) -> None:
    """The seeding's events are consumed, so a message counted later is the test's own."""
    wait_until(
        lambda: notification_queue(compose),
        EVENT_DEADLINE,
        done=lambda messages: messages == 0,
        description=f"{NOTIFICATION_QUEUE} empty",
    )


def assert_notified_once(
    client: ApiClient, compose: Compose, passenger: Passenger, disruption_id: str
) -> None:
    """One notification within the deadline, and still one once the queue has nothing left that
    could add a duplicate (TD-005)."""
    wait_until(
        lambda: len(disruption_notifications(client, passenger, disruption_id)),
        EVENT_DEADLINE,
        done=lambda count: count >= 1,
        description=f"a notification of disruption {disruption_id}",
    )
    wait_for_drained_queue(compose)
    assert len(disruption_notifications(client, passenger, disruption_id)) == 1


# --- recovery (platform-foundation: Deployed event path recovers ...) ---------------------------


def test_nfr_rel_02_event_waits_in_queue_through_broker_restart(
    compose, client, staff, network, passenger
):
    wait_for_drained_queue(compose)
    compose.stop("notification-worker")

    disruption = register_disruption(client, staff, network)
    # In the queue before the restart, so delivery afterwards proves the queue kept it, not that
    # the relay published late (TD-005).
    wait_until(
        lambda: notification_queue(compose),
        EVENT_DEADLINE,
        done=lambda messages: messages >= 1,
        description=f"the disruption's event waiting in {NOTIFICATION_QUEUE}",
    )
    compose.restart("rabbitmq")
    compose.up("rabbitmq")
    compose.up("notification-worker")

    assert_notified_once(client, compose, passenger, disruption["disruption_id"])


def test_nfr_avl_04_notification_consumer_catches_up_after_downtime(
    compose, client, staff, network, passenger
):
    wait_for_drained_queue(compose)
    compose.stop("notification-worker")

    disruption = register_disruption(client, staff, network)
    compose.up("notification-worker")

    assert_notified_once(client, compose, passenger, disruption["disruption_id"])


def test_nfr_avl_04_ticketing_catches_up_after_downtime(compose, client, staff, network):
    occupancy_path = f"/api/v1/trips/{network.later_trip_id}/occupancy"
    # Ticketing holds the trip before the change, so no backfill can explain the new capacity.
    assert client.get("ticketing", occupancy_path)["capacity"] == 50
    compose.stop("ticketing")

    status, trip = client.put(
        "core",
        f"/api/v1/admin/trips/{network.later_trip_id}/capacity",
        body={"capacity": 70},
        token=staff,
        with_status=True,
    )
    assert (status, trip["capacity"]) == (200, 70)
    compose.up("ticketing")

    wait_until(
        lambda: client.get("ticketing", occupancy_path)["capacity"],
        EVENT_DEADLINE,
        done=lambda capacity: capacity == 70,
        description="ticketing's capacity of the trip",
    )


def test_nfr_rel_02_change_made_while_broker_down_is_delivered(
    compose, client, staff, network, passenger
):
    compose.stop("rabbitmq")

    status, disruption = register_disruption(client, staff, network, with_status=True)
    assert status == 201
    compose.start("rabbitmq")
    # Only waiting: the relay and the worker reconnect by themselves, no container is restarted.
    wait_for_healthy_stack(compose)

    assert_notified_once(client, compose, passenger, disruption["disruption_id"])


# --- availability (platform-foundation: Functions without events stay available ...) -------------


def test_nfr_avl_02_consultation_while_broker_down(compose, client, network):
    trip_day = network.departures.next.astimezone(LISBON).date()
    compose.stop("rabbitmq")

    status, lines = client.get("core", "/api/v1/lines", with_status=True)
    assert status == 200
    assert network.line_id in {line["line_id"] for line in lines["items"]}

    status, timetable = client.get(
        "core", f"/api/v1/lines/{network.line_id}/timetable?date={trip_day}", with_status=True
    )
    assert status == 200
    assert timetable["schedule_id"] == network.schedule_id

    status, departures = client.get(
        "core", f"/api/v1/stops/{network.stop_ids[0]}/departures", with_status=True
    )
    assert status == 200
    assert network.next_trip_id in {departure["trip_id"] for departure in departures["items"]}

    status, trip = client.get("core", f"/api/v1/trips/{network.next_trip_id}", with_status=True)
    assert status == 200
    assert (trip["line_id"], date.fromisoformat(trip["service_day"])) == (
        network.line_id,
        trip_day,
    )


def test_nfr_avl_02_purchase_and_validation_while_broker_down(
    compose, client, staff, network, passenger
):
    ticket_type_id = create_ticket_type(client, staff, network.run_id)
    occupancy_path = f"/api/v1/trips/{network.next_trip_id}/occupancy"
    # Ticketing holds the trip before the broker stops (spec: a trip that ticketing already holds).
    assert client.get("ticketing", occupancy_path)["occupancy"] == 0
    compose.stop("rabbitmq")

    token = sign_in(client, passenger.email, passenger.password)
    status, purchase = client.post(
        "ticketing",
        "/api/v1/purchases",
        body={"ticket_type_id": ticket_type_id},
        token=token,
        idempotency_key=str(uuid.uuid4()),
        with_status=True,
    )
    assert status == 201
    # Core generates no trip that has started, so the test waits for its next departure (TD-004).
    starts = network.departures.next
    wait_until(
        lambda: datetime.now(timezone.utc),
        (starts - datetime.now(timezone.utc)).total_seconds() + EVENT_DEADLINE,
        done=lambda now: now > starts + timedelta(seconds=1),
        description=f"the trip departing at {starts:%H:%M} UTC under way",
    )
    status, validation = client.post(
        "ticketing",
        "/api/v1/validations",
        body={
            "ticket_id": purchase["ticket_id"],
            "trip_id": network.next_trip_id,
            "stop_id": network.stop_ids[0],
            "validated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        },
        token=token,
        idempotency_key=str(uuid.uuid4()),
        with_status=True,
    )
    assert (status, validation["decision"]) == (200, "accepted")
    wait_until(
        lambda: client.get("ticketing", occupancy_path)["occupancy"],
        EVENT_DEADLINE,
        done=lambda occupancy: occupancy == 1,
        description="the boarding counted in the trip's occupancy",
    )


def test_nfr_avl_02_access_rules_apply_while_broker_down(
    compose, client, staff, network, passenger
):
    ticket_type_id = create_ticket_type(client, staff, network.run_id)
    tickets_before = client.get("ticketing", "/api/v1/tickets", token=passenger.token)
    compose.stop("rabbitmq")

    with pytest.raises(ApiError) as refused:
        client.post(
            "ticketing",
            "/api/v1/purchases",
            body={"ticket_type_id": ticket_type_id},
            idempotency_key=str(uuid.uuid4()),
        )

    assert refused.value.status == 401
    assert client.get("ticketing", "/api/v1/tickets", token=passenger.token) == tickets_before
