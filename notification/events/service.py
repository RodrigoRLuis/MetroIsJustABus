"""What a consumed core event does in notification (add-core-event-consumer TD-003, TD-004, TD-006,
TD-008). No SQL and no broker: the caller runs handle inside one database transaction."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from notification.events.contract import Event

ACCOUNT_DELETED = "core.account.deleted"
# The second part of a core event type names the resource it changed (core.<resource>.<verb>).
RESOURCE_TYPES = ("line", "stop", "trip", "schedule", "disruption")


class Outcome(StrEnum):
    DUPLICATE = "duplicate"
    STALE = "stale"
    # A fresh change. Matching (#43) starts here.
    ACCEPTED = "accepted"
    ACCOUNT_DATA_DELETED = "account data deleted"


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    # Rows deleted per table, for account deletion only. Counts, never the account id (TD-006).
    deleted: dict[str, int] | None = None

    def describe(self) -> str:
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


def resource_of(event: Event) -> tuple[str, uuid.UUID]:
    resource_type = event.event_type.split(".")[1]
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"{event.event_type} changes no line, stop, trip, schedule or disruption")
    # Every data schema of these resources requires <resource>_id (contracts/schemas/).
    return resource_type, uuid.UUID(event.data[f"{resource_type}_id"])


class EventService:
    def __init__(self, store: EventStore):
        self.store = store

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
        return Result(Outcome.ACCEPTED)
