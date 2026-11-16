from datetime import datetime, timezone

import pytest

from notification.channels import default_channels
from notification.services import DeliveryService, EventProcessor

TRIP = "33333333-3333-4333-8333-333333333333"


class FlakyChannel:
    """Fails the first `failures` deliveries, then succeeds."""

    name = "in_app"

    def __init__(self, failures):
        self.failures = failures
        self.calls = []

    def deliver(self, notification, timeout_seconds):
        self.calls.append((notification["notification_id"], timeout_seconds))
        if len(self.calls) <= self.failures:
            raise TimeoutError("passenger@example.org did not answer")


class Crash(BaseException):
    """Stands for the process dying: nothing gets a chance to handle it."""


@pytest.fixture
def pending(repository_factory, clock, subscribe, make_event, new_id, notifications_of):
    """One pending notification; returns the account that owns it."""
    account = new_id()
    subscribe(account, "trip", TRIP)
    with repository_factory() as repository:
        EventProcessor(repository, clock).process(
            make_event("core.trip.cancelled", {"trip_id": TRIP})
        )
    assert [row["status"] for row in notifications_of(account)] == ["pending"]
    return account


def deliver(repository_factory, clock, channel):
    with repository_factory() as repository:
        return DeliveryService(repository, {"in_app": channel}, clock).deliver_due()


def test_fr_not_02_in_app_notification_is_delivered(
    repository_factory, clock, pending, notifications_of
):
    clock.advance(1)
    with repository_factory() as repository:
        assert DeliveryService(repository, default_channels(), clock).deliver_due() == 1

    [notification] = notifications_of(pending)
    assert notification["status"] == "delivered"
    assert notification["attempts"] == 1
    assert notification["delivered_at"] == clock()
    assert notification["last_error"] is None

    # Delivered once: another pass has nothing to do.
    with repository_factory() as repository:
        assert DeliveryService(repository, default_channels(), clock).deliver_due() == 0


def test_fr_not_04_failed_delivery_is_retried_with_backoff(
    repository_factory, clock, pending, notifications_of
):
    channel = FlakyChannel(failures=2)

    assert deliver(repository_factory, clock, channel) == 1
    [notification] = notifications_of(pending)
    assert (notification["status"], notification["attempts"]) == ("pending", 1)
    # Only the error type is kept: the message could hold personal data.
    assert notification["last_error"] == "TimeoutError"
    assert channel.calls[0][1] == 2.0

    # Not due again until the first backoff interval (1 s) has passed.
    clock.advance(0.9)
    assert deliver(repository_factory, clock, channel) == 0
    clock.advance(0.1)
    assert deliver(repository_factory, clock, channel) == 1
    assert notifications_of(pending)[0]["attempts"] == 2

    # Second interval is 2 s.
    clock.advance(1.9)
    assert deliver(repository_factory, clock, channel) == 0
    clock.advance(0.1)
    assert deliver(repository_factory, clock, channel) == 1

    [notification] = notifications_of(pending)
    assert (notification["status"], notification["attempts"]) == ("delivered", 3)
    assert notification["last_error"] is None
    assert len(channel.calls) == 3


def test_fr_not_04_retries_exhausted_marks_failed(
    repository_factory, clock, pending, notifications_of
):
    channel = FlakyChannel(failures=99)
    waits = []
    for interval in (1, 2, 4, 8):
        assert deliver(repository_factory, clock, channel) == 1
        assert notifications_of(pending)[0]["status"] == "pending"
        waits.append(interval)
        clock.advance(interval)
    # The fifth attempt is the fourth retry: after it the notification is given up.
    assert deliver(repository_factory, clock, channel) == 1

    [notification] = notifications_of(pending)
    assert (notification["status"], notification["attempts"]) == ("failed", 5)
    assert notification["last_error"] == "TimeoutError"
    assert notification["delivered_at"] is None
    assert waits == [1, 2, 4, 8]

    clock.advance(3600)
    assert deliver(repository_factory, clock, channel) == 0
    assert len(channel.calls) == 5


def test_fr_not_04_unknown_channel_is_a_delivery_failure(
    repository_factory, clock, pending, notifications_of
):
    with repository_factory() as repository:
        assert DeliveryService(repository, {}, clock).deliver_due() == 1
    [notification] = notifications_of(pending)
    assert (notification["status"], notification["last_error"]) == ("pending", "KeyError")


@pytest.mark.parametrize(
    "start",
    [
        # 00:59:59 UTC is 01:59:59 in Lisbon just before clocks go back an hour (2026-10-25).
        datetime(2026, 10, 25, 0, 59, 59, tzinfo=timezone.utc),
        # Clocks go forward (2026-03-29 01:00 UTC).
        datetime(2026, 3, 29, 0, 59, 59, tzinfo=timezone.utc),
        # Across midnight, when a trip of the previous service day may still be running.
        datetime(2026, 11, 15, 23, 59, 59, tzinfo=timezone.utc),
    ],
)
def test_fr_not_04_backoff_is_unaffected_by_daylight_saving_and_midnight(
    repository_factory, clock, subscribe, make_event, new_id, notifications_of, start
):
    clock.set(start)
    account = new_id()
    subscribe(account, "trip", TRIP)
    with repository_factory() as repository:
        EventProcessor(repository, clock).process(
            make_event("core.trip.cancelled", {"trip_id": TRIP})
        )
    channel = FlakyChannel(failures=1)

    assert deliver(repository_factory, clock, channel) == 1
    [notification] = notifications_of(account)
    assert (notification["next_attempt_at"] - start).total_seconds() == 1
    clock.advance(1)
    assert deliver(repository_factory, clock, channel) == 1
    [notification] = notifications_of(account)
    assert notification["status"] == "delivered"
    assert (notification["delivered_at"] - start).total_seconds() == 1


def test_fr_not_04_crash_during_delivery_leaves_notification_pending(
    repository_factory, clock, pending, notifications_of
):
    class DyingChannel:
        name = "in_app"

        def deliver(self, notification, timeout_seconds):
            raise Crash()

    with pytest.raises(Crash):
        deliver(repository_factory, clock, DyingChannel())

    [notification] = notifications_of(pending)
    assert (notification["status"], notification["attempts"]) == ("pending", 0)

    # After the restart it is delivered, once.
    channel = FlakyChannel(failures=0)
    assert deliver(repository_factory, clock, channel) == 1
    assert deliver(repository_factory, clock, channel) == 0
    assert notifications_of(pending)[0]["status"] == "delivered"
    assert len(channel.calls) == 1


def test_fr_not_03_two_workers_never_claim_the_same_notification(
    database_url, clock, make_event, new_id
):
    from notification.repository import open_repository

    account = new_id()
    with open_repository(database_url) as repository:
        with repository.transaction():
            repository.add_subscription(new_id(), account, "trip", TRIP, clock())
        EventProcessor(repository, clock).process(
            make_event("core.trip.cancelled", {"trip_id": TRIP})
        )

    with open_repository(database_url) as first, open_repository(database_url) as second:
        with first.transaction():
            assert len(first.claim_due(clock(), 10)) == 1
            # The first worker holds the row: the second skips it instead of waiting.
            with second.transaction():
                assert second.claim_due(clock(), 10) == []
        with second.transaction():
            assert len(second.claim_due(clock(), 10)) == 1
