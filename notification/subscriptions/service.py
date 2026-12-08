"""Subscription and preference rules (TD-003, TD-004, TD-006, TD-007): no HTTP, no SQL."""

import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

TARGET_TYPES = ("line", "stop", "trip")
# Order of this tuple is the order in which event types are stored and returned.
EVENT_TYPES = ("delay", "cancellation", "diversion", "schedule_change")
SUBSCRIPTION_LIMIT = 100


class SubscriptionNotFound(LookupError):
    """The account has no subscription with this id (it may belong to another account)."""


class SubscriptionAlreadyExists(Exception):
    """The account is already subscribed to this target."""


class SubscriptionLimitReached(Exception):
    """The account already has SUBSCRIPTION_LIMIT subscriptions."""


class SubscriptionStore(Protocol):
    def lock_account(self, account_id: uuid.UUID) -> None: ...

    def count_subscriptions(self, account_id: uuid.UUID) -> int: ...

    def has_subscription(
        self, account_id: uuid.UUID, target_type: str, target_id: uuid.UUID
    ) -> bool: ...

    def insert_subscription(
        self, account_id: uuid.UUID, target_type: str, target_id: uuid.UUID
    ) -> dict[str, Any]: ...

    def list_subscriptions(self, account_id: uuid.UUID) -> list[dict[str, Any]]: ...

    def set_active(
        self, account_id: uuid.UUID, subscription_id: uuid.UUID, active: bool
    ) -> dict[str, Any] | None: ...

    def delete_subscription(self, account_id: uuid.UUID, subscription_id: uuid.UUID) -> bool: ...

    def find_preferences(self, account_id: uuid.UUID) -> list[str] | None: ...

    def save_preferences(self, account_id: uuid.UUID, event_types: list[str]) -> list[str]: ...


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def subscription(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "subscription_id": str(row["id"]),
        "target_type": row["target_type"],
        "target_id": str(row["target_id"]),
        "active": row["active"],
        "created_at": utc(row["created_at"]),
        "updated_at": utc(row["updated_at"]),
    }


def preferences(event_types: list[str]) -> dict[str, Any]:
    return {"event_types": [kind for kind in EVENT_TYPES if kind in event_types]}


class SubscriptionService:
    def __init__(self, store: SubscriptionStore):
        self.store = store

    def subscribe(
        self, account_id: uuid.UUID, target_type: str, target_id: uuid.UUID
    ) -> dict[str, Any]:
        # The lock serialises one account's subscribes, so concurrent ones cannot pass the limit.
        self.store.lock_account(account_id)
        if self.store.count_subscriptions(account_id) >= SUBSCRIPTION_LIMIT:
            # Retrying the request that created the last subscription is a duplicate, not the limit.
            if self.store.has_subscription(account_id, target_type, target_id):
                raise SubscriptionAlreadyExists(str(target_id))
            raise SubscriptionLimitReached(str(account_id))
        return subscription(self.store.insert_subscription(account_id, target_type, target_id))

    def list_subscriptions(self, account_id: uuid.UUID) -> list[dict[str, Any]]:
        return [subscription(row) for row in self.store.list_subscriptions(account_id)]

    def set_active(
        self, account_id: uuid.UUID, subscription_id: uuid.UUID, active: bool
    ) -> dict[str, Any]:
        row = self.store.set_active(account_id, subscription_id, active)
        if row is None:
            raise SubscriptionNotFound(str(subscription_id))
        return subscription(row)

    def remove(self, account_id: uuid.UUID, subscription_id: uuid.UUID) -> None:
        if not self.store.delete_subscription(account_id, subscription_id):
            raise SubscriptionNotFound(str(subscription_id))

    def get_preferences(self, account_id: uuid.UUID) -> dict[str, Any]:
        stored = self.store.find_preferences(account_id)
        # No stored row: every event type applies, so subscribing alone is enough (TD-003).
        return preferences(list(EVENT_TYPES) if stored is None else stored)

    def replace_preferences(self, account_id: uuid.UUID, event_types: list[str]) -> dict[str, Any]:
        canonical = preferences(event_types)["event_types"]
        return preferences(self.store.save_preferences(account_id, canonical))
