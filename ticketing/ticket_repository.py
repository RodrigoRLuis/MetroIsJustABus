from uuid import UUID

from ticketing.catalogue_repository import ticketing_connection

OWNED_TICKETS = """
    SELECT t.ticket_id, r.ticket_type_id, r.revision, t.state, t.remaining_journeys,
           t.valid_from, t.valid_until
    FROM tickets t
    JOIN purchases p USING (purchase_id, account_id)
    JOIN ticket_type_revisions r USING (revision_id)
    WHERE t.account_id = %s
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
