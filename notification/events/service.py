"""What a consumed core event does in notification (add-core-event-consumer TD-003, TD-004, TD-006,
TD-008; add-notification-matching-and-delivery TD-004, TD-006, TD-007; add-notification-time-windows
TD-003, TD-006). No SQL and no broker: the caller runs handle inside one database transaction."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Protocol

from notification.events.contract import Event
from notification.events.matching import Target, interest_of, targets_of
from notification.subscriptions.windows import TimeWindow, held_until

ACCOUNT_DELETED = "core.account.deleted"
# The second part of a core event type names the resource it changed (core.<resource>.<verb>).
RESOURCE_TYPES = ("line", "stop", "trip", "schedule", "disruption")


class Outcome(StrEnum):
    DUPLICATE = "duplicate"
    STALE = "stale"
    # A fresh change, delivered to the passengers it concerns.
    ACCEPTED = "accepted"
    ACCOUNT_DATA_DELETED = "account data deleted"


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    # Rows deleted per table, for account deletion only. Counts, never the account id (TD-006).
    deleted: dict[str, int] | None = None
    # Notifications delivered, for an accepted change only. A count, never the accounts (TD-007).
    delivered: int | None = None
    # How many of those wait for the passenger's next time window (time windows TD-006).
    held: int = 0

    def describe(self) -> str:
        if self.delivered is not None:
            noun = "notification" if self.delivered == 1 else "notifications"
            held = f", {self.held} held" if self.held else ""
            return f"{self.outcome}, {self.delivered} {noun}{held}"
        if self.deleted is None:
            return str(self.outcome)
        counts = ", ".join(f"{count} {table}" for table, count in self.deleted.items())
        return f"{self.outcome}: {counts}"


class EventStore(Protocol):
    def record_processed(self, event_id: uuid.UUID) -> bool: ...

    def advance_latest_change(
        self,
        resource_type: str,
        resource_id: uuid.UUID,
        occurred_at: datetime,
        event_id: uuid.UUID,
    ) -> bool: ...

    def delete_account_data(self, account_id: uuid.UUID) -> dict[str, int]: ...

    def matched_accounts(
        self, event_type: str, targets: tuple[Target, ...]
    ) -> dict[uuid.UUID, list[TimeWindow]]: ...

    def deliver(
        self, event: Event, event_type: str, deliveries: list[tuple[uuid.UUID, datetime | None]]
    ) -> tuple[int, int]: ...


def resource_of(event: Event) -> tuple[str, uuid.UUID]:
    resource_type = event.event_type.split(".")[1]
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"{event.event_type} changes no line, stop, trip, schedule or disruption")
    # Every data schema of these resources requires <resource>_id (contracts/schemas/).
    return resource_type, uuid.UUID(event.data[f"{resource_type}_id"])


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EventService:
    def __init__(self, store: EventStore, clock: Callable[[], datetime] = utc_now):
        self.store = store
        # The moment of delivery, which decides whether a passenger's windows hold a notification
        # (time windows TD-003). Tests inject it.
        self.clock = clock

    def handle(self, event: Event) -> Result:
        # Recorded first, in the transaction of the effect: a redelivery finds the record (TD-003).
        if not self.store.record_processed(event.event_id):
            return Result(Outcome.DUPLICATE)
        if event.event_type == ACCOUNT_DELETED:
            account_id = uuid.UUID(event.data["account_id"])
            return Result(Outcome.ACCOUNT_DATA_DELETED, self.store.delete_account_data(account_id))
        resource_type, resource_id = resource_of(event)
        if not self.store.advance_latest_change(
            resource_type, resource_id, event.occurred_at, event.event_id
        ):
            return Result(Outcome.STALE)
        delivered, held = self.deliver(event)
        return Result(Outcome.ACCEPTED, delivered=delivered, held=held)

    def deliver(self, event: Event) -> tuple[int, int]:
        """Stores the change's notifications; returns how many, and how many of them are held.

        In the transaction that recorded the event as processed, so a change is delivered once or
        retried whole (TD-004). Stale and duplicate changes never get here (TD-006). A passenger
        outside their time windows gets the notification when the next window opens (time windows
        TD-003, TD-006).
        """
        event_type = interest_of(event)
        targets = targets_of(event)
        if event_type is None or not targets:
            return 0, 0
        matched = self.store.matched_accounts(event_type, targets)
        if not matched:
            return 0, 0
        moment = self.clock()
        deliveries = [
            (account, held_until(windows, moment)) for account, windows in matched.items()
        ]
        return self.store.deliver(event, event_type, deliveries)
