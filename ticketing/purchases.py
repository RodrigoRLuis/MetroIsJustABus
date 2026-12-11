from datetime import timedelta

from platform_common.runtime import ConfigurationError
from ticketing.catalogue import KeyConflict, UnknownType


class TypeUnavailable(Exception):
    pass


class PurchaseIncomplete(Exception):
    pass


class PurchaseCancelled(Exception):
    pass


class SimulatedPayment:
    def __init__(self, mode):
        if mode not in {"approve", "decline"}:
            raise ConfigurationError("TICKETING_PAYMENT_MODE must be approve or decline")
        self.mode = mode

    def approve(self, amount, currency):
        return self.mode == "approve"


class PurchaseReconciliationService:
    incomplete_statuses = ("pending", "completed")

    def __init__(self, transaction):
        self.transaction = transaction

    def list_incomplete(self, account):
        with self.transaction() as repo:
            return repo.list_incomplete(account, self.incomplete_statuses)

    def cancel_incomplete(self, account, purchase_id, reference, *, confirm_no_charge):
        if not confirm_no_charge:
            return False
        with self.transaction() as repo:
            purchase = repo.lock_purchase(account, purchase_id)
            if purchase is None or purchase["status"] not in self.incomplete_statuses:
                return False
            # Read the ticket in a fresh snapshot after any concurrent insert releases its lock.
            if repo.has_ticket(purchase_id):
                return False
            return repo.record_cancellation(purchase_id, reference)


class PurchaseService:
    def __init__(self, transaction, payment, clock):
        self.transaction = transaction
        self.payment = payment
        self.clock = clock

    def buy(self, account, key, type_id):
        with self.transaction() as repo:
            repo.lock_intent(account, key)
            prior = repo.find_purchase(account, key)
            if prior:
                if prior["ticket_type_id"] != type_id:
                    raise KeyConflict
                if prior["cancelled"]:
                    raise PurchaseCancelled
                if prior["status"] == "failed":
                    return None
                if prior["status"] != "completed" or prior["ticket_id"] is None:
                    # Preserve the original intent until an operator definitively resolves it.
                    raise PurchaseIncomplete
                return {
                    "purchase_id": str(prior["purchase_id"]),
                    "ticket_id": str(prior["ticket_id"]),
                }

            locked = repo.lock_type(type_id)
            if locked is None:
                raise UnknownType
            revision = repo.latest_revision(type_id)
            if not locked["active"] or revision is None:
                raise TypeUnavailable
            issued_at = self.clock()
            approved = self.payment.approve(revision["amount"], revision["currency"])
            purchase = repo.record_purchase(
                account, key, revision, issued_at, "completed" if approved else "failed"
            )
            if not approved:
                return None
            end = issued_at + timedelta(minutes=revision["validity_minutes"])
            ticket = repo.issue_ticket(
                purchase, account, revision["permitted_journeys"], issued_at, end
            )
            return {"purchase_id": str(purchase), "ticket_id": str(ticket)}
