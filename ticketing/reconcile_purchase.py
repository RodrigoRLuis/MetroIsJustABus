"""Operator entry point for reconciling purchases in the simulated payment flow."""

import argparse
import os
import sys
from datetime import timezone
from functools import partial
from uuid import UUID

import psycopg

from ticketing.purchase_repository import purchase_transaction
from ticketing.purchases import PurchaseReconciliationService


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="List unresolved purchases for a verified account")
    listing.add_argument("account_id", type=UUID)
    cancel = commands.add_parser("cancel", help="Cancel an incomplete purchase without a ticket")
    cancel.add_argument("account_id", type=UUID)
    cancel.add_argument("purchase_id", type=UUID)
    cancel.add_argument("--reference", required=True, help="Non-personal operational reference")
    cancel.add_argument("--confirm-no-charge", required=True, action="store_true")
    args = parser.parse_args(argv)
    if args.command == "cancel" and not 1 <= len(args.reference.strip()) <= 128:
        parser.error("--reference must contain between 1 and 128 characters")
    url = os.getenv("TICKETING_MIGRATION_DATABASE_URL")
    if not url:
        parser.error("TICKETING_MIGRATION_DATABASE_URL is required")
    # The migration container uses yoyo's driver-qualified URI for the same database.
    if url.startswith("postgresql+psycopg://"):
        url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    service = PurchaseReconciliationService(partial(purchase_transaction, url))
    try:
        if args.command == "list":
            rows = service.list_incomplete(args.account_id)
        else:
            cancelled = service.cancel_incomplete(
                args.account_id, args.purchase_id, args.reference.strip(),
                confirm_no_charge=args.confirm_no_charge,
            )
    except psycopg.Error:
        print("Could not reconcile purchases. Verify the database and retry.", file=sys.stderr)
        return 1
    if args.command == "list":
        for row in rows:
            print(
                row["purchase_id"], row["ticket_type_id"], row["status"],
                row["purchased_at"].astimezone(timezone.utc).isoformat(),
            )
    elif cancelled:
        print("Purchase cancellation recorded.")
    else:
        print("Purchase is ineligible or already cancelled.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
