import json
import threading
from datetime import datetime, timedelta, timezone

import pytest

from notification.domain import InvalidEvent, category_of, parse_event, references, subject_key
from notification.services import EventProcessor

LINE = "11111111-1111-4111-8111-111111111111"
STOP = "22222222-2222-4222-8222-222222222222"
TRIP = "33333333-3333-4333-8333-333333333333"
OTHER = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def process(repository_factory, clock):
    def run(event):
        with repository_factory() as repository:
            return EventProcessor(repository, clock).process(event)

    return run


# Pure rules


def test_fr_not_01_event_categories_and_references():
    assert category_of("core.disruption.changed") == "disruption"
    assert category_of("core.disruption.resolved") == "disruption"
    assert category_of("core.trip.cancelled") == "disruption"
    assert category_of("core.trip.changed") == "network_change"
    assert category_of("core.schedule.published") == "network_change"
    assert category_of("core.line.updated") == "network_change"
    assert category_of("core.account.created") is None
    assert category_of("ticketing.ticket.validated") is None

    data = {
        "trip_id": TRIP.upper(),
        "line_id": LINE,
        "stop_ids": [STOP, "not-a-uuid", 7],
        "line_ids": "not-a-list",
        "description": "ignored",
    }
    assert references(data) == {("trip", TRIP), ("line", LINE), ("stop", STOP)}
    assert references({}) == set()

    event = {"event_type": "core.disruption.changed", "data": {"disruption_id": OTHER}}
    assert subject_key(event) == f"disruption:{OTHER}"
    assert subject_key({"event_type": "core.disruption.changed", "data": {}}) is None


def test_fr_not_05_malformed_event_is_rejected(make_event, serialize):
    valid = json.loads(serialize(make_event(data={"trip_id": TRIP})))
    parsed = parse_event(json.dumps(valid))
    assert parsed["occurred_at"].tzinfo is not None
    assert parsed["data"] == {"trip_id": TRIP}

    broken = [
        b"not json",
        b"\xff\xfe",
        b"[]",
        *[
            json.dumps({key: value for key, value in valid.items() if key != missing})
            for missing in valid
        ],
        json.dumps({**valid, "event_id": "42"}),
        json.dumps({**valid, "event_type": "trip cancelled"}),
        json.dumps({**valid, "occurred_at": "yesterday"}),
        json.dumps({**valid, "occurred_at": "2026-11-15T12:00:00"}),
        json.dumps({**valid, "data": []}),
        json.dumps({**valid, "correlation_id": ""}),
    ]
    for body in broken:
        with pytest.raises(InvalidEvent):
            parse_event(body)


def test_nfr_dat_03_event_instants_are_normalised_to_utc(make_event, serialize):
    wire = json.loads(serialize(make_event()))
    # 00:30 in Lisbon summer time (UTC+1) is 23:30 UTC on the previous day.
    wire["occurred_at"] = "2026-07-02T00:30:00+01:00"
    parsed = parse_event(json.dumps(wire))
    assert parsed["occurred_at"] == datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc)
    wire["occurred_at"] = "2026-07-01T23:30:00Z"
    assert parse_event(json.dumps(wire))["occurred_at"] == parsed["occurred_at"]


# FR-NOT-01


def test_fr_not_01_direct_match_creates_notification(
    process, subscribe, notifications_of, make_event, new_id
):
    account, bystander = new_id(), new_id()
    subscribe(account, "trip", TRIP)
    subscribe(bystander, "trip", OTHER)
    event = make_event("core.disruption.changed", {"disruption_id": new_id(), "trip_ids": [TRIP]})

    assert process(event) == 1

    [notification] = notifications_of(account)
    assert notification["event_id"] == event["event_id"]
    assert notification["event_type"] == "core.disruption.changed"
    assert notification["category"] == "disruption"
    assert notification["channel"] == "in_app"
    assert notification["status"] == "pending"
    assert notification["data"] == event["data"]
    assert notification["occurred_at"] == event["occurred_at"]
    assert notifications_of(bystander) == []


def test_fr_not_01_indirect_match_through_line_and_stop(
    process, subscribe, notifications_of, make_event, new_id
):
    line_subscriber, stop_subscriber, trip_subscriber = new_id(), new_id(), new_id()
    subscribe(line_subscriber, "line", LINE)
    subscribe(stop_subscriber, "stop", STOP)
    subscribe(trip_subscriber, "trip", TRIP)
    event = make_event(
        "core.trip.cancelled", {"trip_id": TRIP, "line_id": LINE, "stop_ids": [OTHER, STOP]}
    )

    assert process(event) == 3
    for account in (line_subscriber, stop_subscriber, trip_subscriber):
        assert [row["event_id"] for row in notifications_of(account)] == [event["event_id"]]


def test_fr_not_01_event_without_relations_matches_only_what_it_names(
    process, subscribe, notifications_of, make_event, new_id
):
    line_subscriber, trip_subscriber = new_id(), new_id()
    subscribe(line_subscriber, "line", LINE)
    subscribe(trip_subscriber, "trip", TRIP)

    assert process(make_event("core.trip.cancelled", {"trip_id": TRIP})) == 1
    assert len(notifications_of(trip_subscriber)) == 1
    assert notifications_of(line_subscriber) == []


def test_fr_not_01_no_match_and_paused_subscription_create_nothing(
    process, subscribe, notifications_of, make_event, new_id
):
    paused, elsewhere = new_id(), new_id()
    subscribe(paused, "line", LINE, active=False)
    subscribe(elsewhere, "line", OTHER)
    # The same id under another target type is a different thing.
    subscribe(elsewhere, "stop", LINE)

    assert process(make_event("core.line.updated", {"line_id": LINE})) == 0
    assert process(make_event("core.disruption.changed", {"disruption_id": new_id()})) == 0
    assert notifications_of(paused) == []
    assert notifications_of(elsewhere) == []


def test_fr_not_01_irrelevant_event_is_recorded_without_notification(
    process, subscribe, notifications_of, make_event, new_id
):
    account = new_id()
    subscribe(account, "line", LINE)
    event = make_event("core.account.created", {"line_id": LINE})

    assert process(event) == 0
    assert notifications_of(account) == []
    # Recorded as processed: making it relevant later does not replay it.
    assert process({**event, "event_type": "core.line.updated"}) == 0
    assert notifications_of(account) == []


# FR-NOT-02


def _set_preferences(repository_factory, clock, account, in_app, categories):
    with repository_factory() as repository, repository.transaction():
        repository.put_preferences(account, {"in_app": in_app}, categories, clock())


def test_fr_not_02_disabled_channel_creates_nothing(
    process, subscribe, notifications_of, make_event, new_id, repository_factory, clock
):
    muted, listening = new_id(), new_id()
    subscribe(muted, "line", LINE)
    subscribe(listening, "line", LINE)
    _set_preferences(repository_factory, clock, muted, False, ["disruption", "network_change"])

    assert process(make_event("core.trip.cancelled", {"trip_id": TRIP, "line_id": LINE})) == 1
    assert notifications_of(muted) == []
    assert len(notifications_of(listening)) == 1


def test_fr_not_02_category_not_of_interest_creates_nothing(
    process, subscribe, notifications_of, make_event, new_id, repository_factory, clock
):
    account = new_id()
    subscribe(account, "line", LINE)
    _set_preferences(repository_factory, clock, account, True, ["disruption"])

    assert process(make_event("core.line.updated", {"line_id": LINE})) == 0
    assert notifications_of(account) == []
    assert process(make_event("core.trip.cancelled", {"trip_id": TRIP, "line_id": LINE})) == 1
    assert [row["category"] for row in notifications_of(account)] == ["disruption"]


# FR-NOT-03


def test_fr_not_03_duplicate_event_creates_no_second_notification(
    process, subscribe, notifications_of, make_event, new_id
):
    account = new_id()
    subscribe(account, "trip", TRIP)
    event = make_event("core.trip.cancelled", {"trip_id": TRIP})

    assert process(event) == 1
    assert process(event) == 0
    assert process(dict(event)) == 0
    assert len(notifications_of(account)) == 1


def test_fr_not_03_several_matching_subscriptions_create_one_notification(
    process, subscribe, notifications_of, make_event, new_id
):
    account = new_id()
    subscribe(account, "line", LINE)
    subscribe(account, "stop", STOP)
    subscribe(account, "trip", TRIP)
    event = make_event(
        "core.trip.cancelled", {"trip_id": TRIP, "line_id": LINE, "stop_ids": [STOP]}
    )

    assert process(event) == 1
    assert len(notifications_of(account)) == 1


def test_fr_not_03_failure_midway_stores_nothing_and_event_can_be_retried(
    repository_factory, clock, subscribe, notifications_of, make_event, new_id
):
    account = new_id()
    subscribe(account, "trip", TRIP)
    event = make_event("core.trip.cancelled", {"trip_id": TRIP})

    with repository_factory() as repository:
        original = repository.add_notification

        def fail_after_insert(notification):
            original(notification)
            raise RuntimeError("database went away")

        repository.add_notification = fail_after_insert
        try:
            with pytest.raises(RuntimeError):
                EventProcessor(repository, clock).process(event)
        finally:
            del repository.add_notification

    assert notifications_of(account) == []
    with repository_factory() as repository:
        assert EventProcessor(repository, clock).process(event) == 1
    assert len(notifications_of(account)) == 1


def test_fr_not_03_concurrent_processing_creates_one_notification(
    database_url, clock, make_event, new_id
):
    from notification.repository import open_repository

    account = new_id()
    with open_repository(database_url) as repository, repository.transaction():
        repository.add_subscription(new_id(), account, "trip", TRIP, clock())
    event = make_event("core.trip.cancelled", {"trip_id": TRIP})
    start = threading.Barrier(8)
    created, errors = [], []

    def worker():
        try:
            with open_repository(database_url) as repository:
                start.wait(timeout=10)
                created.append(EventProcessor(repository, clock).process(event))
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sorted(created) == [0] * 7 + [1]
    with open_repository(database_url) as repository:
        assert len(repository.list_notifications(account, 100, 0)) == 1


# NFR-REL-06


def test_nfr_rel_06_stale_update_is_not_notified(
    process, subscribe, notifications_of, make_event, new_id, clock
):
    account, disruption = new_id(), new_id()
    subscribe(account, "line", LINE)
    data = {"disruption_id": disruption, "line_ids": [LINE]}
    newer = make_event("core.disruption.changed", {**data, "status": "resolved"})
    older = make_event(
        "core.disruption.changed",
        {**data, "status": "active"},
        occurred_at=clock() - timedelta(minutes=5),
    )

    assert process(newer) == 1
    assert process(older) == 0
    assert [row["data"]["status"] for row in notifications_of(account)] == ["resolved"]


def test_nfr_rel_06_newer_update_is_notified(
    process, subscribe, notifications_of, make_event, new_id, clock
):
    account, disruption = new_id(), new_id()
    subscribe(account, "line", LINE)
    data = {"disruption_id": disruption, "line_ids": [LINE]}

    assert process(make_event("core.disruption.changed", {**data, "status": "active"})) == 1
    clock.advance(300)
    assert process(make_event("core.disruption.changed", {**data, "status": "resolved"})) == 1
    # An older event about another disruption is not stale: staleness is per subject.
    unrelated = make_event(
        "core.disruption.changed",
        {"disruption_id": new_id(), "line_ids": [LINE]},
        occurred_at=clock() - timedelta(hours=1),
    )
    assert process(unrelated) == 1
    assert len(notifications_of(account)) == 3
