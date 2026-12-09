"""What each consumed core event does, without a database (FR-NOT-05, FR-ACC-05, NFR-COM-06,
NFR-REL-06, FR-NOT-01 to FR-NOT-03; TD-003, TD-004, TD-006, TD-008 of add-core-event-consumer;
TD-004, TD-006 of add-notification-matching-and-delivery; FR-SUB-04, TD-003, TD-006 of
add-notification-time-windows)."""

import uuid
from dataclasses import replace
from datetime import datetime, time, timezone

import pytest

from notification.events.contract import parse
from notification.events.matching import targets_of
from notification.events.service import EventService, Outcome, Result, resource_of
from notification.subscriptions.windows import LISBON, TimeWindow
from testsupport.core_events import body, core_event


class FakeStore:
    """Answers as configured and records every call, so the tests see what the service asked for."""

    def __init__(self, first_time: bool = True, fresh: bool = True, matched=None):
        self.first_time = first_time
        self.fresh = fresh
        # The passengers a change reaches, each with their time windows.
        self.matched = {uuid.uuid4(): [], uuid.uuid4(): []} if matched is None else matched
        self.calls: list[tuple] = []

    def record_processed(self, event_id):
        self.calls.append(("record_processed", event_id))
        return self.first_time

    def advance_latest_change(self, resource_type, resource_id, occurred_at, event_id):
        self.calls.append(
            ("advance_latest_change", resource_type, resource_id, occurred_at, event_id)
        )
        return self.fresh

    def delete_account_data(self, account_id):
        self.calls.append(("delete_account_data", account_id))
        return {"subscriptions": 2, "notification_preferences": 1, "notifications": 3}

    def matched_accounts(self, event_type, targets):
        self.calls.append(("matched_accounts", event_type, targets))
        return self.matched

    def deliver(self, event, event_type, deliveries):
        self.calls.append(("deliver", event, event_type, deliveries))
        return len(deliveries), sum(1 for _, held_until in deliveries if held_until is not None)


def event(event_type: str, **kwargs):
    return parse(body(core_event(event_type, **kwargs)))


def test_nfr_com_06_duplicate_event_has_no_effect():
    for event_type in ("core.trip.cancelled", "core.account.deleted"):
        store = FakeStore(first_time=False)
        consumed = event(event_type)

        result = EventService(store).handle(consumed)

        assert result == Result(Outcome.DUPLICATE)
        assert store.calls == [("record_processed", consumed.event_id)]


def test_nfr_rel_06_older_change_is_stale():
    store = FakeStore(fresh=False)
    consumed = event("core.trip.delayed")

    result = EventService(store).handle(consumed)

    assert result == Result(Outcome.STALE)
    assert store.calls == [
        ("record_processed", consumed.event_id),
        (
            "advance_latest_change",
            "trip",
            uuid.UUID(consumed.data["trip_id"]),
            consumed.occurred_at,
            consumed.event_id,
        ),
    ]


@pytest.mark.parametrize(
    "event_type, resource_type",
    [
        ("core.line.updated", "line"),
        ("core.line.created", "line"),
        ("core.stop.deactivated", "stop"),
        ("core.trip.cancelled", "trip"),
        ("core.schedule.published", "schedule"),
        ("core.disruption.registered", "disruption"),
    ],
)
def test_fr_not_05_fresh_change_is_accepted(event_type, resource_type):
    store = FakeStore()
    consumed = event(event_type)

    result = EventService(store).handle(consumed)

    assert result.outcome == Outcome.ACCEPTED
    resource_id = uuid.UUID(consumed.data[f"{resource_type}_id"])
    assert store.calls[1] == (
        "advance_latest_change",
        resource_type,
        resource_id,
        consumed.occurred_at,
        consumed.event_id,
    )


def test_fr_acc_05_account_deleted_deletes_account_data():
    store = FakeStore()
    account_id = uuid.uuid4()
    consumed = event("core.account.deleted", data={"account_id": str(account_id)})

    result = EventService(store).handle(consumed)

    assert result.outcome == Outcome.ACCOUNT_DATA_DELETED
    assert store.calls == [
        ("record_processed", consumed.event_id),
        ("delete_account_data", account_id),
    ]
    # No newest-change row for an account, and the log text holds counts, not the account id.
    assert result.describe() == (
        "account data deleted: 2 subscriptions, 1 notification_preferences, 3 notifications"
    )
    assert str(account_id) not in result.describe()


def test_nfr_rel_06_only_core_resources_have_a_newest_change():
    consumed = event("core.trip.delayed")
    other = replace(consumed, event_type="core.account.updated", data={"account_id": "x"})

    with pytest.raises(ValueError):
        resource_of(other)


# 2026-12-08 is a Tuesday; December is on UTC+0.
TUESDAY_0630 = datetime(2026, 12, 8, 6, 30, tzinfo=LISBON)
TUESDAY_0800 = datetime(2026, 12, 8, 8, 0, tzinfo=LISBON)
MORNINGS = TimeWindow(("mon", "tue", "wed", "thu", "fri"), time(7, 0), time(9, 30))


def uncaused(event_type: str):
    data = core_event(event_type)["data"]
    data.pop("cause_disruption_id", None)
    return event(event_type, data=data)


def test_fr_not_02_accepted_change_is_delivered_with_its_targets():
    ana, rui = uuid.uuid4(), uuid.uuid4()
    store = FakeStore(matched={ana: [], rui: []})
    consumed = uncaused("core.trip.delayed")

    result = EventService(store, clock=lambda: TUESDAY_0630).handle(consumed)

    assert result == Result(Outcome.ACCEPTED, delivered=2)
    # Delivered in the same handle call, after the event was recorded and found fresh.
    assert [call[0] for call in store.calls] == [
        "record_processed",
        "advance_latest_change",
        "matched_accounts",
        "deliver",
    ]
    assert store.calls[-2] == ("matched_accounts", "delay", targets_of(consumed))
    # Without time windows, both are delivered at once.
    assert store.calls[-1] == ("deliver", consumed, "delay", [(ana, None), (rui, None)])
    assert result.describe() == "accepted, 2 notifications"
    assert Result(Outcome.ACCEPTED, delivered=1).describe() == "accepted, 1 notification"


def test_fr_not_03_duplicate_or_stale_change_delivers_nothing():
    for store in (FakeStore(first_time=False), FakeStore(fresh=False)):
        consumed = event("core.trip.cancelled")

        result = EventService(store).handle(consumed)

        assert result.outcome in (Outcome.DUPLICATE, Outcome.STALE)
        assert result.delivered is None
        assert "deliver" not in [call[0] for call in store.calls]


def test_fr_not_01_change_without_interest_or_targets_delivers_nothing():
    empty_scope = core_event("core.disruption.updated")["data"]
    empty_scope.update(line_ids=[], stop_ids=[], trip_ids=[])
    changes = [
        # No event type of interest: a capacity change, and a line nobody can follow yet.
        event("core.trip.updated"),
        event("core.line.created"),
        # No targets: a trip event caused by a disruption (the example carries the cause), and a
        # disruption whose scope names nothing.
        event("core.trip.delayed"),
        event("core.disruption.updated", data=empty_scope),
    ]
    for consumed in changes:
        store = FakeStore()

        result = EventService(store).handle(consumed)

        assert result == Result(Outcome.ACCEPTED, delivered=0), consumed.event_type
        assert "deliver" not in [call[0] for call in store.calls]
        assert result.describe() == "accepted, 0 notifications"


def test_fr_sub_04_passenger_outside_windows_held_until_next_window():
    ana, rui = uuid.uuid4(), uuid.uuid4()
    store = FakeStore(matched={ana: [MORNINGS], rui: []})
    consumed = uncaused("core.trip.cancelled")

    result = EventService(store, clock=lambda: TUESDAY_0630).handle(consumed)

    seven = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)
    assert store.calls[-1] == ("deliver", consumed, "cancellation", [(ana, seven), (rui, None)])
    assert result == Result(Outcome.ACCEPTED, delivered=2, held=1)
    assert result.describe() == "accepted, 2 notifications, 1 held"
    assert str(ana) not in result.describe()


def test_fr_sub_04_passenger_inside_window_delivered_at_once():
    ana = uuid.uuid4()
    store = FakeStore(matched={ana: [MORNINGS]})
    consumed = uncaused("core.trip.cancelled")

    result = EventService(store, clock=lambda: TUESDAY_0800).handle(consumed)

    assert store.calls[-1] == ("deliver", consumed, "cancellation", [(ana, None)])
    assert result == Result(Outcome.ACCEPTED, delivered=1)
    assert result.describe() == "accepted, 1 notification"


def test_fr_not_01_change_nobody_follows_stores_nothing():
    store = FakeStore(matched={})

    result = EventService(store).handle(uncaused("core.trip.cancelled"))

    assert result == Result(Outcome.ACCEPTED, delivered=0)
    assert "deliver" not in [call[0] for call in store.calls]
