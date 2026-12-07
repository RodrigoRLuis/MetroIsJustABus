"""Each write uses one PostgreSQL transaction at the default READ COMMITTED isolation."""

from hashlib import sha256

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ticketing.catalogue import UnknownType, commercial_terms_changed, present, replay

LATEST = """
    SELECT t.ticket_type_id, t.active, r.revision, r.name, r.conditions,
           r.validity_minutes, r.permitted_journeys,
           jsonb_build_object('amount', r.amount, 'currency', r.currency) AS price
    FROM ticket_types t
    JOIN LATERAL (
        SELECT * FROM ticket_type_revisions WHERE ticket_type_id = t.ticket_type_id
        ORDER BY revision DESC LIMIT 1
    ) r ON true
"""


def representation(row):
    return {**row, "ticket_type_id": str(row["ticket_type_id"])}


def append_revision(conn, type_id, revision, terms):
    conn.execute(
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


class CatalogueRepository:
    def __init__(self, url):
        self.url = url

    def connect(self):
        if not self.url:
            raise psycopg.OperationalError("Missing Ticketing database configuration")
        return psycopg.connect(
            self.url, connect_timeout=2, options="-c statement_timeout=200ms", row_factory=dict_row
        )

    def available(self):
        with self.connect() as conn:
            return [
                representation(row)
                for row in conn.execute(LATEST + " WHERE t.active ORDER BY t.ticket_type_id")
            ]

    def detail(self, type_id):
        with self.connect() as conn:
            row = conn.execute(
                LATEST + " WHERE t.active AND t.ticket_type_id=%s", (type_id,)
            ).fetchone()
            if row is None:
                raise UnknownType
            return representation(row)

    def create(self, staff_id, key, terms):
        digest = sha256(key.encode()).digest()
        lookup = (
            "SELECT payload, response FROM ticket_type_creation_requests"
            " WHERE staff_id=%s AND key_digest=%s"
        )
        with self.connect() as conn:
            record = conn.execute(lookup, (staff_id, digest)).fetchone()
            if record:
                return replay(record, terms)
            row = conn.execute(
                "INSERT INTO ticket_types (active) VALUES (%s) RETURNING ticket_type_id",
                (terms["active"],),
            ).fetchone()
            type_id = row["ticket_type_id"]
            append_revision(conn, type_id, 1, terms)
            result = present(type_id, 1, terms)
            inserted = conn.execute(
                "INSERT INTO ticket_type_creation_requests"
                " (staff_id,key_digest,ticket_type_id,payload,response) VALUES (%s,%s,%s,%s,%s)"
                " ON CONFLICT (staff_id,key_digest) DO NOTHING RETURNING ticket_type_id",
                (staff_id, digest, type_id, Jsonb(terms), Jsonb(result)),
            ).fetchone()
            if inserted:
                return result
            # A concurrent creation won this key. Discard our speculative type and revision.
            conn.rollback()
            return replay(conn.execute(lookup, (staff_id, digest)).fetchone(), terms)

    def replace(self, type_id, terms):
        with self.connect() as conn:
            locked = conn.execute(
                "SELECT active FROM ticket_types WHERE ticket_type_id=%s FOR UPDATE", (type_id,)
            ).fetchone()
            if locked is None:
                raise UnknownType
            current = conn.execute(LATEST + " WHERE t.ticket_type_id=%s", (type_id,)).fetchone()
            revision = current["revision"] if current else 0
            if current is None or commercial_terms_changed(current, terms):
                revision += 1
                append_revision(conn, type_id, revision, terms)
            if locked["active"] != terms["active"]:
                conn.execute(
                    "UPDATE ticket_types SET active=%s WHERE ticket_type_id=%s",
                    (terms["active"], type_id),
                )
            return present(type_id, revision, terms)
