"""Subscription and preference rules without a database (FR-SUB-01, FR-SUB-02, FR-SUB-03; TD-003,
TD-004, TD-006, TD-007 of add-subscriptions-and-preferences)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from notification.subscriptions.service import (
    EVENT_TYPES,
    SUBSCRIPTION_LIMIT,
    SubscriptionAlreadyExists,
    SubscriptionLimitReached,
    SubscriptionNotFound,
    SubscriptionService,
)

CREATED = datetime(2026, 12, 6, 9, 15, tzinfo=timezone.utc)


class FakeStore:
    """In-memory store with the same uniqueness rule as the database."""

    def __init__(self):
        self.rows: list[dict] = []
        self.preferences: dict[uuid.UUID, list[str]] = {}
        self.locked: list[uuid.UUID] = []

    def lock_account(self, account_id):
        self.locked.append(account_id)

    def count_subscriptions(self, account_id):
        return sum(row["account_id"] == account_id for row in self.rows)

    def has_subscription(self, account_id, target_type, target_id):
        return any(
            (row["account_id"], row["target_type"], row["target_id"])
            == (account_id, target_type, target_id)
            for row in self.rows
        )

    def insert_subscription(self, account_id, target_type, target_id):
        if self.has_subscription(account_id, target_type, target_id):
            raise SubscriptionAlreadyExists(str(target_id))
        row = {
            "id": uuid.uuid4(),
            "account_id": account_id,
            "target_type": target_type,
            "target_id": target_id,
            "active": True,
            "created_at": CREATED,
            "updated_at": CREATED,
        }
        self.rows.append(row)
        return row

    def list_subscriptions(self, account_id):
        return [row for row in self.rows if row["account_id"] == account_id]

    def set_active(self, account_id, subscription_id, active):
        for row in self.rows:
            if (row["id"], row["account_id"]) == (subscription_id, account_id):
                row["active"] = active
                return row
        return None

    def delete_subscription(self, account_id, subscription_id):
        before = len(self.rows)
        self.rows = [
            row for row in self.rows
            if (row["id"], row["account_id"]) != (subscription_id, account_id)
        ]
        return len(self.rows) < before

    def find_preferences(self, account_id):
        return self.preferences.get(account_id)

    def save_preferences(self, account_id, event_types):
        self.preferences[account_id] = list(event_types)
        return self.preferences[account_id]


@pytest.fixture
def store():
    return FakeStore()


def test_fr_sub_03_passenger_without_preferences_gets_all_event_types(store):
    service = SubscriptionService(store)

    assert service.get_preferences(uuid.uuid4()) == {"event_types": list(EVENT_TYPES)}
    assert EVENT_TYPES == ("delay", "cancellation", "diversion", "schedule_change")


def test_fr_sub_03_empty_preferences_are_kept_and_not_defaulted(store):
    service = SubscriptionService(store)
    account = uuid.uuid4()

    assert service.replace_preferences(account, []) == {"event_types": []}
    assert service.get_preferences(account) == {"event_types": []}


def test_fr_sub_03_preferences_are_stored_in_canonical_order(store):
    service = SubscriptionService(store)
    account = uuid.uuid4()

    result = service.replace_preferences(account, ["schedule_change", "delay"])

    assert result == {"event_types": ["delay", "schedule_change"]}
    assert store.preferences[account] == ["delay", "schedule_change"]


def test_fr_sub_01_subscribe_returns_active_subscription_in_utc(store):
    target = uuid.uuid4()
    store_row_time = datetime(2026, 10, 25, 1, 30, tzinfo=timezone(timedelta(hours=1)))
    service = SubscriptionService(store)
    account = uuid.uuid4()

    created = service.subscribe(account, "trip", target)
    store.rows[0]["created_at"] = store_row_time  # as the database may return it (WEST)

    assert created["target_type"] == "trip" and created["target_id"] == str(target)
    assert created["active"] is True
    assert created["created_at"] == "2026-12-06T09:15:00Z"
    assert service.list_subscriptions(account)[0]["created_at"] == "2026-10-25T00:30:00Z"
    assert store.locked == [account]


def test_fr_sub_01_limit_reached_raises_subscription_limit_reached(store):
    service = SubscriptionService(store)
    account = uuid.uuid4()
    targets = [uuid.uuid4() for _ in range(SUBSCRIPTION_LIMIT)]
    for target in targets:
        service.subscribe(account, "stop", target)

    with pytest.raises(SubscriptionLimitReached):
        service.subscribe(account, "stop", uuid.uuid4())
    # Retrying the request that created the last subscription is still a duplicate, not the limit.
    with pytest.raises(SubscriptionAlreadyExists):
        service.subscribe(account, "stop", targets[-1])
    # The limit is per account.
    service.subscribe(uuid.uuid4(), "stop", uuid.uuid4())
    assert SUBSCRIPTION_LIMIT == 100
    assert store.count_subscriptions(account) == 100


def test_fr_sub_01_duplicate_below_limit_raises_already_exists(store):
    service = SubscriptionService(store)
    account, line = uuid.uuid4(), uuid.uuid4()
    service.subscribe(account, "line", line)

    with pytest.raises(SubscriptionAlreadyExists):
        service.subscribe(account, "line", line)


def test_fr_sub_02_missing_or_foreign_subscription_raises_not_found(store):
    service = SubscriptionService(store)
    owner, intruder = uuid.uuid4(), uuid.uuid4()
    created = service.subscribe(owner, "line", uuid.uuid4())
    subscription_id = uuid.UUID(created["subscription_id"])

    for account, target_id in ((intruder, subscription_id), (owner, uuid.uuid4())):
        with pytest.raises(SubscriptionNotFound):
            service.set_active(account, target_id, False)
        with pytest.raises(SubscriptionNotFound):
            service.remove(account, target_id)

    assert service.list_subscriptions(owner)[0]["active"] is True
    service.remove(owner, subscription_id)
    with pytest.raises(SubscriptionNotFound):
        service.remove(owner, subscription_id)
