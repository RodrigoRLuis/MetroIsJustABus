from uuid import UUID

from ticketing.catalogue_repository import ticketing_connection

TICKET_COLUMNS = """
    t.ticket_id, r.ticket_type_id, r.revision, t.remaining_journeys, t.valid_from, t.valid_until
"""
TICKET_JOINS = """
    FROM tickets t
    JOIN purchases p USING (purchase_id, account_id)
    JOIN ticket_type_revisions r USING (revision_id)
"""
OWNED_TICKETS = f"""
    SELECT {TICKET_COLUMNS}, t.state
    {TICKET_JOINS}
    WHERE t.account_id = %s
"""
# Resolve the same precedence as TicketLifecycle.state_at before applying any page limit.
STAFF_TICKETS = f"""
    WITH staff_tickets AS (
        SELECT {TICKET_COLUMNS}, t.account_id, p.purchased_at,
               CASE
                   WHEN t.state = 'exhausted' OR t.remaining_journeys = 0 THEN 'exhausted'
                   WHEN t.state = 'expired' OR t.valid_until <= %(at)s THEN 'expired'
                   ELSE 'issued'
               END AS state
        {TICKET_JOINS}
    )
"""


class TicketRepository:
    def __init__(self, url: str | None):
        self.url = url

    def list_owned(self, account_id: UUID):
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                OWNED_TICKETS + " ORDER BY t.valid_from DESC, t.ticket_id",
                (account_id,),
            ).fetchall()

    def find_owned(self, account_id: UUID, ticket_id: UUID):
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                OWNED_TICKETS + " AND t.ticket_id = %s",
                (account_id, ticket_id),
            ).fetchone()

    def list_staff(self, filters, *, at, limit, after):
        cursor_time, cursor_id = after or (None, None)
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                STAFF_TICKETS + """
                SELECT * FROM staff_tickets
                WHERE (%(account_id)s::uuid IS NULL OR account_id = %(account_id)s)
                  AND (%(ticket_type_id)s::uuid IS NULL OR ticket_type_id = %(ticket_type_id)s)
                  AND (%(state)s::text IS NULL OR state = %(state)s)
                  AND (%(start)s::timestamptz IS NULL OR purchased_at >= %(start)s)
                  AND (%(end)s::timestamptz IS NULL OR purchased_at < %(end)s)
                  AND (%(cursor_time)s::timestamptz IS NULL
                       OR (purchased_at, ticket_id) < (%(cursor_time)s, %(cursor_id)s))
                ORDER BY purchased_at DESC, ticket_id DESC
                LIMIT %(limit)s
                """,
                {**filters, "at": at, "limit": limit,
                 "cursor_time": cursor_time, "cursor_id": cursor_id},
            ).fetchall()

    def find_staff(self, ticket_id, at):
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                STAFF_TICKETS + " SELECT * FROM staff_tickets WHERE ticket_id = %(ticket_id)s",
                {"at": at, "ticket_id": ticket_id},
            ).fetchone()
