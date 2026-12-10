from contextlib import contextmanager
from hashlib import sha256

from ticketing.catalogue_repository import ticketing_connection


@contextmanager
def purchase_transaction(url):
    with ticketing_connection(url) as conn:
        yield PurchaseRepository(conn)


def stored_key(key):
    # The newline originally distinguished digests from header values, which cannot contain it.
    # Preserve the prefix so existing purchases can still be replayed.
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
            "SELECT p.purchase_id, p.status, r.ticket_type_id, t.ticket_id,"
            " c.purchase_id IS NOT NULL AS cancelled FROM purchases p"
            " JOIN ticket_type_revisions r USING (revision_id)"
            " LEFT JOIN tickets t USING (purchase_id)"
            " LEFT JOIN purchase_cancellations c USING (purchase_id)"
            " WHERE p.account_id=%s AND p.idempotency_key=%s",
            (account, stored_key(key)),
        ).fetchone()

    def list_incomplete(self, account):
        return self.conn.execute(
            "SELECT p.purchase_id, p.status, p.purchased_at, r.ticket_type_id FROM purchases p"
            " JOIN ticket_type_revisions r USING (revision_id)"
            " WHERE p.account_id=%s AND p.status IN ('pending', 'completed')"
            " AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.purchase_id=p.purchase_id)"
            " AND NOT EXISTS (SELECT 1 FROM purchase_cancellations c"
            "                 WHERE c.purchase_id=p.purchase_id)"
            " ORDER BY p.purchased_at, p.purchase_id",
            (account,),
        ).fetchall()

    def cancel_incomplete(self, account, purchase_id, reference):
        # Serialize operators and wait for any ticket insert holding a foreign-key lock.
        # The next statement gets a fresh snapshot after the lock is acquired.
        purchase = self.conn.execute(
            "SELECT purchase_id FROM purchases"
            " WHERE account_id=%s AND purchase_id=%s AND status IN ('pending', 'completed')"
            " FOR UPDATE",
            (account, purchase_id),
        ).fetchone()
        if purchase is None:
            return False
        return self.conn.execute(
            "INSERT INTO purchase_cancellations (purchase_id, reference)"
            " SELECT %s, %s WHERE NOT EXISTS (SELECT 1 FROM tickets WHERE purchase_id=%s)"
            " ON CONFLICT (purchase_id) DO NOTHING RETURNING purchase_id",
            (purchase_id, reference, purchase_id),
        ).fetchone() is not None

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
