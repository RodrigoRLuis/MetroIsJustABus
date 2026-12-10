"""Value types of the staff audit read (TD-007 of add-history-and-audit)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

ENTITY_TYPES = ("stop", "line", "schedule", "trip", "disruption", "account")


@dataclass(frozen=True)
class AuditFilter:
    """Filters of the audit read; None leaves a filter out. The period is [occurred_from,
    occurred_until), compared as UTC instants."""

    occurred_from: datetime | None = None
    occurred_until: datetime | None = None
    entity_type: str | None = None
    entity_id: uuid.UUID | None = None
    actor_account_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Position:
    """Keyset position in the read's order (occurred_at, audit_entry_id), both descending."""

    occurred_at: datetime
    audit_entry_id: uuid.UUID
