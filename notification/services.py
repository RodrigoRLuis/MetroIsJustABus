"""Notification business rules. No HTTP and no SQL here."""

import uuid
from datetime import datetime, timedelta
from typing import Any, Callable

from notification.domain import (
    BACKOFF_SECONDS,
    CATEGORIES,
    CHANNELS,
    DELIVERY_TIMEOUT_SECONDS,
    Conflict,
    category_of,
    references,
    subject_key,
)

Clock = Callable[[], datetime]


class NotFound(Exception):
    """The resource does not exist for this account."""


def default_preferences() -> dict[str, Any]:
    return {
        "channels": {channel: True for channel in CHANNELS},
        "event_categories": list(CATEGORIES),
    }


def _new_id() -> str:
    return str(uuid.uuid4())


class SubscriptionService:
    def __init__(self, repository: Any, clock: Clock):
        self.repository = repository
        self.clock = clock

    def create(self, account_id: str, target_type: str, target_id: str) -> dict[str, Any]:
        with self.repository.transaction():
            created = self.repository.add_subscription(
                _new_id(), account_id, target_type, target_id.lower(), self.clock()
            )
        if created is None:
            raise Conflict()
        return created

    def list(self, account_id: str) -> list[dict[str, Any]]:
        with self.repository.transaction():
            return self.repository.list_subscriptions(account_id)

    def update(
        self, account_id: str, subscription_id: str, changes: dict[str, Any]
    ) -> dict[str, Any]:
        if "target_id" in changes:
            changes = {**changes, "target_id": changes["target_id"].lower()}
        with self.repository.transaction():
            updated = self.repository.update_subscription(
                account_id, subscription_id, changes, self.clock()
            )
        if updated is None:
            raise NotFound()
        return updated

    def delete(self, account_id: str, subscription_id: str) -> None:
        with self.repository.transaction():
            deleted = self.repository.delete_subscription(account_id, subscription_id)
        if not deleted:
            raise NotFound()


class PreferenceService:
    def __init__(self, repository: Any, clock: Clock):
        self.repository = repository
        self.clock = clock

    def get(self, account_id: str) -> dict[str, Any]:
        with self.repository.transaction():
            stored = self.repository.get_preferences(account_id)
        return stored or default_preferences()

    def replace(
        self, account_id: str, channels: dict[str, bool], event_categories: list[str]
    ) -> dict[str, Any]:
        with self.repository.transaction():
            self.repository.put_preferences(account_id, channels, event_categories, self.clock())
        return {"channels": channels, "event_categories": event_categories}


class EventProcessor:
    """Turns one core event into the notifications it calls for, in one transaction."""

    def __init__(self, repository: Any, clock: Clock):
        self.repository = repository
        self.clock = clock

    def process(self, event: dict[str, Any]) -> int:
        with self.repository.transaction():
            now = self.clock()
            # Recording the event first makes a redelivery, or a second worker, stop here.
            if not self.repository.record_event(event["event_id"], now):
                return 0
            category = category_of(event["event_type"])
            if category is None:
                return 0
            subject = subject_key(event)
            if subject and not self.repository.advance_subject(subject, event["occurred_at"]):
                return 0
            accounts = self.repository.matching_accounts(references(event["data"]))
            if not accounts:
                return 0
            stored = self.repository.preferences_for(accounts)
            created = 0
            for account_id in accounts:
                preferences = stored.get(account_id) or default_preferences()
                if category not in preferences["event_categories"]:
                    continue
                for channel in CHANNELS:
                    if not preferences["channels"].get(channel, False):
                        continue
                    created += self.repository.add_notification(
                        {
                            "notification_id": _new_id(),
                            "account_id": account_id,
                            "event_id": event["event_id"],
                            "event_type": event["event_type"],
                            "category": category,
                            "data": event["data"],
                            "channel": channel,
                            "next_attempt_at": now,
                            "occurred_at": event["occurred_at"],
                            "created_at": now,
                        }
                    )
            return created


class DeliveryService:
    """Delivers due notifications and records the outcome of every attempt."""

    def __init__(
        self,
        repository: Any,
        channels: dict[str, Any],
        clock: Clock,
        backoff_seconds: tuple[int, ...] = BACKOFF_SECONDS,
        timeout_seconds: float = DELIVERY_TIMEOUT_SECONDS,
    ):
        self.repository = repository
        self.channels = channels
        self.clock = clock
        self.backoff_seconds = backoff_seconds
        self.timeout_seconds = timeout_seconds

    def deliver_due(self, limit: int = 100) -> int:
        """Attempt up to `limit` due notifications. Returns how many were attempted."""
        attempted = 0
        while attempted < limit and self._deliver_next():
            attempted += 1
        return attempted

    def _deliver_next(self) -> bool:
        # One transaction per notification: the row stays locked while it is being delivered,
        # and a crash rolls the claim back so the notification is still pending afterwards.
        with self.repository.transaction():
            now = self.clock()
            claimed = self.repository.claim_due(now, 1)
            if not claimed:
                return False
            notification = claimed[0]
            attempts = notification["attempts"] + 1
            try:
                self.channels[notification["channel"]].deliver(notification, self.timeout_seconds)
            except Exception as error:
                # Only the error's type is stored: messages may carry personal data.
                code = type(error).__name__
                if attempts > len(self.backoff_seconds):
                    self.repository.mark_failed(notification["notification_id"], attempts, code)
                else:
                    wait = timedelta(seconds=self.backoff_seconds[attempts - 1])
                    self.repository.mark_retry(
                        notification["notification_id"], attempts, now + wait, code
                    )
            else:
                self.repository.mark_delivered(notification["notification_id"], attempts, now)
            return True


class NotificationHistory:
    def __init__(self, repository: Any):
        self.repository = repository

    def list(self, account_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
        with self.repository.transaction():
            return self.repository.list_notifications(account_id, limit, offset)

    def get(self, account_id: str, notification_id: str) -> dict[str, Any]:
        with self.repository.transaction():
            found = self.repository.get_notification(account_id, notification_id)
        if found is None:
            raise NotFound()
        return found
