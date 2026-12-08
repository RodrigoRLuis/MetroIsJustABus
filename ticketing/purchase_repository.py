from contextlib import contextmanager
from hashlib import sha256

from ticketing.catalogue_repository import ticketing_connection


@contextmanager
def purchase_transaction(url):
    with ticketing_connection(url) as conn:
        yield PurchaseRepository(conn)


def stored_key(key):
    # A newline cannot occur in an HTTP header. This namespace keeps digest entries
    # distinct from legacy raw keys while bounding each new PostgreSQL index entry.
    return "\nsha256:" + sha256(key.encode()).hexdigest()


class PurchaseRepository:
    def __init__(self, conn):
        self.conn = conn

    def lock_intent(self, account, key):
        digest = sha256(account.bytes + key.encode()).digest()
        lock_id = int.from_bytes(digest[:8], "big", signed=True)
        self.conn.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (lock_id,))

    def find_purchase(self, account, key):
        return self.conn.execute(
            "SELECT p.purchase_id, p.status, r.ticket_type_id, t.ticket_id FROM purchases p"
            " JOIN ticket_type_revisions r USING (revision_id)"
            " LEFT JOIN tickets t USING (purchase_id)"
            " WHERE p.account_id=%s AND p.idempotency_key IN (%s,%s)",
            (account, key, stored_key(key)),
        ).fetchone()

    def lock_type(self, type_id):
        return self.conn.execute(
            "SELECT active FROM ticket_types WHERE ticket_type_id=%s FOR SHARE", (type_id,)
        ).fetchone()

    def latest_revision(self, type_id):
        return self.conn.execute(
            "SELECT revision_id, amount, currency, validity_minutes, permitted_journeys"
            " FROM ticket_type_revisions WHERE ticket_type_id=%s ORDER BY revision DESC LIMIT 1",
            (type_id,),
        ).fetchone()

    def record_purchase(self, account, key, revision, issued_at, status):
        return self.conn.execute(
            "INSERT INTO purchases (account_id, idempotency_key, revision_id, amount, currency,"
            " purchased_at, status) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING purchase_id",
            (
                account,
                stored_key(key),
                revision["revision_id"],
                revision["amount"],
                revision["currency"],
                issued_at,
                status,
            ),
        ).fetchone()["purchase_id"]

    def issue_ticket(self, purchase, account, journeys, start, end):
        return self.conn.execute(
            "INSERT INTO tickets (purchase_id, account_id, state, remaining_journeys,"
            " valid_from, valid_until) VALUES (%s,%s,'issued',%s,%s,%s) RETURNING ticket_id",
            (purchase, account, journeys, start, end),
        ).fetchone()["ticket_id"]
