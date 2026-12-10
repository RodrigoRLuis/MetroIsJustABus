"""Each write uses one PostgreSQL transaction at the default READ COMMITTED isolation."""

from contextlib import contextmanager
from hashlib import sha256

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from platform_common.runtime import ConfigurationError

CATALOGUE_COLUMNS = """
    SELECT t.ticket_type_id, t.active, r.revision, r.name, r.conditions,
           r.validity_minutes, r.permitted_journeys,
           jsonb_build_object('amount', r.amount, 'currency', r.currency) AS price
    FROM ticket_types t
"""
LATEST_REVISION = """
    (
        SELECT * FROM ticket_type_revisions WHERE ticket_type_id = t.ticket_type_id
        ORDER BY revision DESC LIMIT 1
    ) r ON true
"""
LATEST = CATALOGUE_COLUMNS + " JOIN LATERAL " + LATEST_REVISION
STAFF_LATEST = CATALOGUE_COLUMNS + " LEFT JOIN LATERAL " + LATEST_REVISION
CATALOGUE_CHECKOUT_TIMEOUT = 0.05
CATALOGUE_STATEMENT_TIMEOUT_MS = 150


def representation(row):
    return {**row, "ticket_type_id": str(row["ticket_type_id"])}


def ticketing_connection(url):
    if not url:
        raise psycopg.OperationalError("Missing Ticketing database configuration")
    return psycopg.connect(
        url, connect_timeout=2, options="-c statement_timeout=200ms", row_factory=dict_row
    )


@contextmanager
def catalogue_transaction(url):
    with ticketing_connection(url) as conn:
        yield CatalogueRepository(conn)


def open_catalogue_pool(url):
    try:
        conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        raise ConfigurationError("TICKETING_DATABASE_URL is not a valid PostgreSQL DSN") from None
    # libpq has a two-second connect floor. The request waits for the pool independently.
    return ConnectionPool(
        url,
        kwargs={
            "autocommit": True,
            "connect_timeout": 2,
            "options": f"-c statement_timeout={CATALOGUE_STATEMENT_TIMEOUT_MS}ms",
            "row_factory": dict_row,
        },
        min_size=1,
        max_size=4,
        max_waiting=8,
        timeout=CATALOGUE_CHECKOUT_TIMEOUT,
        num_workers=1,
        open=True,
    )


@contextmanager
def catalogue_read_transaction(pool):
    with pool.connection() as conn:
        yield CatalogueRepository(conn)


class CatalogueRepository:
    def __init__(self, conn):
        self.conn = conn

    def available(self):
        return [
            representation(row)
            for row in self.conn.execute(LATEST + " WHERE t.active ORDER BY t.ticket_type_id")
        ]

    def staff_types(self, active):
        rows = self.conn.execute(
            STAFF_LATEST + " WHERE (%s::boolean IS NULL OR t.active = %s)"
            " ORDER BY t.ticket_type_id",
            (active, active),
        )
        return [
            representation(row) if row["revision"] is not None else {
                "ticket_type_id": str(row["ticket_type_id"]),
                "active": row["active"],
                "revision": None,
            }
            for row in rows
        ]

    def latest(self, type_id, *, active_only=False):
        query = LATEST + " WHERE t.ticket_type_id=%s"
        if active_only:
            query += " AND t.active"
        row = self.conn.execute(query, (type_id,)).fetchone()
        return representation(row) if row else None

    def find_request(self, staff_id, key):
        return self.conn.execute(
            "SELECT payload, response FROM ticket_type_creation_requests"
            " WHERE staff_id=%s AND key_digest=%s",
            (staff_id, sha256(key.encode()).digest()),
        ).fetchone()

    def insert_type(self, active):
        return self.conn.execute(
            "INSERT INTO ticket_types (active) VALUES (%s) RETURNING ticket_type_id", (active,)
        ).fetchone()["ticket_type_id"]

    def insert_request(self, staff_id, key, type_id, terms, result):
        return (
            self.conn.execute(
                "INSERT INTO ticket_type_creation_requests"
                " (staff_id,key_digest,ticket_type_id,payload,response) VALUES (%s,%s,%s,%s,%s)"
                " ON CONFLICT (staff_id,key_digest) DO NOTHING RETURNING ticket_type_id",
                (staff_id, sha256(key.encode()).digest(), type_id, Jsonb(terms), Jsonb(result)),
            ).fetchone()
            is not None
        )

    def rollback(self):
        self.conn.rollback()

    def lock_type(self, type_id):
        return self.conn.execute(
            "SELECT active FROM ticket_types WHERE ticket_type_id=%s FOR UPDATE", (type_id,)
        ).fetchone()

    def set_active(self, type_id, active):
        self.conn.execute(
            "UPDATE ticket_types SET active=%s WHERE ticket_type_id=%s", (active, type_id)
        )

    def append_revision(self, type_id, revision, terms):
        self.conn.execute(
            "INSERT INTO ticket_type_revisions (ticket_type_id, revision, name, amount, currency,"
            " validity_minutes, permitted_journeys, conditions) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                type_id,
                revision,
                terms["name"],
                terms["price"]["amount"],
                terms["price"]["currency"],
                terms["validity_minutes"],
                terms["permitted_journeys"],
                terms["conditions"],
            ),
        )
