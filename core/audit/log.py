"""The audit writer of TD-005 (add-history-and-audit): one entry per committed staff command, on the
command's own connection, so the change, its events and its entry commit together or not at all
(TD-001)."""

import uuid
from datetime import datetime
from typing import Any, Protocol

import psycopg
from psycopg.types.json import Jsonb

from core.database import DependencyUnavailable


class AuditRecorder(Protocol):
    """What a staff service needs: the actor is bound once per request, not passed per command."""

    def record(
        self,
        entity_type: str,
        entity_id: uuid.UUID | str,
        action: str,
        snapshot: dict[str, Any],
        occurred_at: datetime,
        correlation_id: str,
    ) -> None: ...


class AuditLog:
    def __init__(self, connection: Any, actor_account_id: uuid.UUID | str):
        self.connection = connection
        self.actor_account_id = actor_account_id

    def record(
        self,
        entity_type: str,
        entity_id: uuid.UUID | str,
        action: str,
        snapshot: dict[str, Any],
        occurred_at: datetime,
        correlation_id: str,
    ) -> None:
        """Any database error becomes DependencyUnavailable (503), like Outbox.append: the
        caller's transaction then rolls back the change with its entry."""
        try:
            self.connection.execute(
                """
                INSERT INTO audit_entries
                  (occurred_at, actor_account_id, entity_type, entity_id, action, correlation_id,
                   snapshot)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    occurred_at,
                    str(self.actor_account_id),
                    entity_type,
                    str(entity_id),
                    action,
                    correlation_id,
                    Jsonb(snapshot),
                ),
            )
        except psycopg.Error as error:
            raise DependencyUnavailable("The core audit trail could not be written.") from error
