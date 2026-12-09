from contextlib import contextmanager

from ticketing.catalogue_repository import ticketing_connection
from ticketing.ticket_repository import OWNED_TICKETS

DECISION_COLUMNS = (
    "validation_id, ticket_id, trip_id, stop_id, validated_at, submitted_at, decision, reason_code"
)


class ValidationRepository:
    def __init__(self, url):
        self.url = url

    @contextmanager
    def transaction(self):
        with ticketing_connection(self.url) as conn:
            yield ValidationTransaction(conn)

    def history(self, *, limit, after, **filters):
        after_at, after_id = after or (None, None)
        with ticketing_connection(self.url) as conn:
            rows = conn.execute(
                """
                WITH matching AS NOT MATERIALIZED (
                    SELECT v.validation_id, v.ticket_id, v.trip_id, v.stop_id, v.validated_at,
                           v.decision, v.reason_code
                    FROM validations v
                    JOIN tickets t USING (ticket_id, account_id)
                    JOIN purchases p USING (purchase_id, account_id)
                    JOIN ticket_type_revisions r USING (revision_id)
                    WHERE v.ticket_id = COALESCE(%(ticket_id)s::uuid, v.ticket_id)
                      AND r.ticket_type_id = COALESCE(%(ticket_type_id)s::uuid, r.ticket_type_id)
                      AND v.line_id = COALESCE(%(line_id)s::uuid, v.line_id)
                      AND v.trip_id = COALESCE(%(trip_id)s::uuid, v.trip_id)
                      AND v.stop_id = COALESCE(%(stop_id)s::uuid, v.stop_id)
                      AND v.validated_at >= COALESCE(%(start)s::timestamptz, '-infinity')
                      AND v.validated_at < COALESCE(%(end)s::timestamptz, 'infinity')
                ), totals AS (
                    SELECT count(*) FILTER (WHERE decision = 'accepted') AS accepted_count,
                           count(*) FILTER (WHERE decision = 'rejected') AS rejected_count
                    FROM matching
                ), page AS (
                    SELECT * FROM matching
                    WHERE %(after_at)s::timestamptz IS NULL
                       OR (validated_at, validation_id) <
                          (%(after_at)s::timestamptz, %(after_id)s::uuid)
                    ORDER BY validated_at DESC, validation_id DESC
                    LIMIT %(limit)s
                )
                SELECT page.*, totals.accepted_count, totals.rejected_count
                FROM totals LEFT JOIN page ON TRUE
                ORDER BY page.validated_at DESC, page.validation_id DESC
                """,
                {**filters, "limit": limit, "after_at": after_at, "after_id": after_id},
            ).fetchall()
        totals = rows[0]
        page = rows if totals["validation_id"] is not None else []
        return page, totals["accepted_count"], totals["rejected_count"]


class ValidationTransaction:
    def __init__(self, conn):
        self.conn = conn

    def find_ticket(self, account, ticket_id, *, lock=False):
        query = OWNED_TICKETS + " AND t.ticket_id = %s"
        if lock:
            query += " FOR NO KEY UPDATE OF t"
        return self.conn.execute(query, (account, ticket_id)).fetchone()

    def find_decision(self, account, key):
        return self.conn.execute(
            f"SELECT {DECISION_COLUMNS} FROM validations "
            "WHERE account_id = %s AND idempotency_key = %s",
            (account, key),
        ).fetchone()

    def record(self, account, key, intent, line_id, instant, reason):
        return self.conn.execute(
            f"""
            INSERT INTO validations (account_id, idempotency_key, ticket_id, trip_id, stop_id,
                line_id, submitted_at, validated_at, decision, reason_code)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (account_id, idempotency_key) DO NOTHING
            RETURNING {DECISION_COLUMNS}
            """,
            (
                account, key, intent.ticket_id, intent.trip_id, intent.stop_id, line_id,
                intent.submitted_at, instant, "accepted" if reason is None else "rejected", reason,
            ),
        ).fetchone()

    def consume(self, account, ticket_id, lifecycle):
        self.conn.execute(
            "UPDATE tickets SET state = %s, remaining_journeys = %s "
            "WHERE account_id = %s AND ticket_id = %s",
            (lifecycle.stored_state, lifecycle.remaining_journeys, account, ticket_id),
        )
