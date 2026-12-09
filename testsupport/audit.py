"""An in-memory audit recorder for the unit tests of core's staff services (TD-005 of
add-history-and-audit)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RecordedEntry:
    entity_type: str
    entity_id: str
    action: str
    snapshot: dict[str, Any]
    occurred_at: datetime
    correlation_id: str


class MemoryAudit:
    def __init__(self) -> None:
        self.entries: list[RecordedEntry] = []

    def record(
        self,
        entity_type: str,
        entity_id: uuid.UUID | str,
        action: str,
        snapshot: dict[str, Any],
        occurred_at: datetime,
        correlation_id: str,
    ) -> None:
        self.entries.append(
            RecordedEntry(
                entity_type, str(entity_id), action, snapshot, occurred_at, correlation_id
            )
        )

    def actions(self) -> list[tuple[str, str]]:
        return [(entry.entity_type, entry.action) for entry in self.entries]
