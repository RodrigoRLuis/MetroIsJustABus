"""What each consumed core event does, without a database (FR-NOT-05, FR-ACC-05, NFR-COM-06,
NFR-REL-06; TD-003, TD-004, TD-006, TD-008 of add-core-event-consumer)."""

import uuid

import pytest

from notification.events.contract import parse
from notification.events.service import EventService, Outcome, Result, resource_of
from testsupport.core_events import body, core_event


class FakeStore:
    """Answers as configured and records every call, so the tests see what the service asked for."""

    def __init__(self, first_time: bool = True, fresh: bool = True):
        self.first_time = first_time
        self.fresh = fresh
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

    assert result == Result(Outcome.ACCEPTED)
    assert result.describe() == "accepted"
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
    other = type(consumed)(
        consumed.event_id, "core.account.updated", consumed.occurred_at, "c", {"account_id": "x"}
    )

    with pytest.raises(ValueError):
        resource_of(other)
