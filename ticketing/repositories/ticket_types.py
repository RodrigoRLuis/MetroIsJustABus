"""Ticketing-owned PostgreSQL queries and atomic catalogue changes."""

import hashlib
import json
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from platform_common.db import transaction
from ticketing.domain.ticket_types import (
    MAX_INTEGER,
    DatabaseUnavailable,
    KeyConflict,
    NameConflict,
    NotFound,
    VersionConflict,
    utc_timestamp,
)
from ticketing.repositories.connection import connect

CURRENT = """SELECT r.*, t.created_at AS identity_created_at FROM ticket_types t
    JOIN ticket_type_revisions r
    ON r.ticket_type_id=t.id AND r.version=t.current_version"""


def representation(row):
    return {
        "id": str(row["ticket_type_id"]),
        "revision_id": str(row["id"]),
        "version": row["version"],
        "name": row["name"],
        "price": {"amount": row["amount"], "currency": row["currency"]},
        "validity_duration_seconds": row["validity_duration_seconds"],
        "conditions_of_use": row["conditions_of_use"],
        "permitted_journeys": row["permitted_journeys"],
        "is_active": row["is_active"],
        "created_at": utc_timestamp(row["identity_created_at"]),
        "updated_at": utc_timestamp(row["created_at"]),
    }


class TicketTypeRepository:
    def __init__(self, database_url):
        self.database_url = database_url

    @contextmanager
    def connection(self, *, snapshot=False):
        try:
            with connect(
                self.database_url,
                connect_timeout=1,
                row_factory=dict_row,
                options="-c statement_timeout=1000 -c lock_timeout=500",
            ) as connection:
                if snapshot:
                    connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                with transaction(connection):
                    yield connection
        except psycopg.errors.UniqueViolation as error:
            if error.diag.constraint_name == "ticket_types_normalized_name_key":
                raise NameConflict() from None
            raise
        except (
            psycopg.OperationalError,
            psycopg.InterfaceError,
            psycopg.errors.QueryCanceled,
            psycopg.errors.LockNotAvailable,
        ):
            raise DatabaseUnavailable() from None

    @staticmethod
    def insert_revision(connection, definition, type_id, revision_id, version, now):
        connection.execute(
            """INSERT INTO ticket_type_revisions
            (id, ticket_type_id, version, name, amount, currency, validity_duration_seconds,
             conditions_of_use, permitted_journeys, is_active, created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                revision_id,
                type_id,
                version,
                definition.name,
                definition.amount,
                definition.currency,
                definition.validity_duration_seconds,
                definition.conditions_of_use,
                definition.permitted_journeys,
                definition.is_active,
                now,
            ),
        )

    def create(self, definition, principal_scope, key, now):
        fingerprint = hashlib.sha256(
            json.dumps(
                definition.payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
            ).encode()
        ).hexdigest()
        type_id, revision_id = uuid4(), uuid4()
        body = {
            **definition.payload(),
            "id": str(type_id),
            "revision_id": str(revision_id),
            "version": 1,
            "created_at": utc_timestamp(now),
            "updated_at": utc_timestamp(now),
        }
        location = f"/api/v1/admin/ticket-types/{type_id}"
        with self.connection() as connection:
            reserved = connection.execute(
                """INSERT INTO ticket_type_creation_requests
                (principal_scope, idempotency_key, request_fingerprint, response, location,
                 ticket_type_id, revision_id, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (principal_scope, idempotency_key) DO NOTHING
                RETURNING idempotency_key""",
                (
                    principal_scope,
                    key,
                    fingerprint,
                    Jsonb(body),
                    location,
                    type_id,
                    revision_id,
                    now,
                ),
            ).fetchone()
            if reserved is None:
                original = connection.execute(
                    """SELECT * FROM ticket_type_creation_requests
                    WHERE principal_scope=%s AND idempotency_key=%s""",
                    (principal_scope, key),
                ).fetchone()
                if original["request_fingerprint"] != fingerprint:
                    raise KeyConflict()
                return original["response"], original["location"]
            connection.execute(
                """INSERT INTO ticket_types
                (id, current_version, name, created_at, updated_at) VALUES (%s,1,%s,%s,%s)""",
                (type_id, definition.name, now, now),
            )
            self.insert_revision(connection, definition, type_id, revision_id, 1, now)
        return body, location

    def replace(self, type_id, expected_version, definition, now):
        with self.connection() as connection:
            current = connection.execute(
                "SELECT * FROM ticket_types WHERE id=%s FOR UPDATE", (type_id,)
            ).fetchone()
            if current is None:
                raise NotFound()
            if current["current_version"] != expected_version or expected_version == MAX_INTEGER:
                raise VersionConflict()
            revision_id = uuid4()
            self.insert_revision(
                connection, definition, type_id, revision_id, expected_version + 1, now
            )
            connection.execute(
                """UPDATE ticket_types SET current_version=%s, name=%s,
                updated_at=%s WHERE id=%s""",
                (expected_version + 1, definition.name, now, type_id),
            )
            return representation(
                connection.execute(CURRENT + " WHERE t.id=%s", (type_id,)).fetchone()
            )

    def get(self, type_id, *, public=True):
        with self.connection() as connection:
            row = connection.execute(
                CURRENT + " WHERE t.id=%s" + (" AND r.is_active" if public else ""), (type_id,)
            ).fetchone()
            if row is None:
                raise NotFound()
            return representation(row)

    def list(self, limit, offset, *, public=True, is_active=None):
        selected = True if public else is_active
        where = "" if selected is None else " WHERE r.is_active=%s"
        params = () if selected is None else (selected,)
        with self.connection(snapshot=True) as connection:
            total = connection.execute(
                "SELECT count(*) AS total FROM (" + CURRENT + where + ") q", params
            ).fetchone()["total"]
            rows = connection.execute(
                CURRENT + where + " ORDER BY t.created_at, t.id LIMIT %s OFFSET %s",
                (*params, limit, offset),
            ).fetchall()
            return {
                "items": [representation(row) for row in rows],
                "limit": limit,
                "offset": offset,
                "total": total,
            }
