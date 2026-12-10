"""Persistence of accounts: SQL only, no business rules."""

import uuid
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.accounts.model import Account, EmailAlreadyRegistered

ACCOUNT_COLUMNS = "id, email, display_name, role, created_at"


def account(row: dict[str, Any]) -> Account:
    return Account(row["id"], row["email"], row["display_name"], row["role"], row["created_at"])


class AccountRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def _one(self, query: str, params: tuple) -> dict[str, Any] | None:
        return self.connection.cursor(row_factory=dict_row).execute(query, params).fetchone()

    def insert(
        self, email: str, password_hash: str, display_name: str, role: str, created_at: datetime
    ) -> Account:
        # The unique index on lower(email) decides between concurrent registrations (invariant 4).
        try:
            row = self._one(
                "INSERT INTO accounts (email, password_hash, display_name, role, created_at)"
                f" VALUES (%s, %s, %s, %s, %s) RETURNING {ACCOUNT_COLUMNS}",
                (email, password_hash, display_name, role, created_at),
            )
        except psycopg.errors.UniqueViolation as error:
            raise EmailAlreadyRegistered() from error
        assert row is not None
        return account(row)

    def find_credentials(self, email: str) -> tuple[Account, str] | None:
        row = self._one(
            f"SELECT {ACCOUNT_COLUMNS}, password_hash FROM accounts"
            " WHERE lower(email) = lower(%s) AND deleted_at IS NULL",
            (email,),
        )
        return (account(row), row["password_hash"]) if row else None

    def list_active(self, role: str) -> list[Account]:
        rows = self.connection.cursor(row_factory=dict_row).execute(
            f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE role = %s AND deleted_at IS NULL"
            " ORDER BY created_at, id",
            (role,),
        )
        return [account(row) for row in rows]

    def find_active(self, account_id: uuid.UUID) -> Account | None:
        row = self._one(
            f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE id = %s AND deleted_at IS NULL",
            (account_id,),
        )
        return account(row) if row else None

    def update_display_name(self, account_id: uuid.UUID, display_name: str) -> Account | None:
        row = self._one(
            f"UPDATE accounts SET display_name = %s WHERE id = %s AND deleted_at IS NULL"
            f" RETURNING {ACCOUNT_COLUMNS}",
            (display_name, account_id),
        )
        return account(row) if row else None

    def find_password_hash(self, account_id: uuid.UUID) -> str | None:
        """The active account's hash, or None when the account is missing or deleted."""
        row = self._one(
            "SELECT password_hash FROM accounts WHERE id = %s AND deleted_at IS NULL",
            (account_id,),
        )
        return row["password_hash"] if row else None

    def replace_password_hash(
        self, account_id: uuid.UUID, expected_hash: str, new_hash: str
    ) -> bool:
        """Compare-and-set: True only if the stored hash was still `expected_hash`.

        Of two concurrent changes, the second waits for the first's row lock, then re-checks the
        condition against the committed hash and matches no row (add-password-change TD-003).
        """
        row = self._one(
            "UPDATE accounts SET password_hash = %s"
            " WHERE id = %s AND password_hash = %s AND deleted_at IS NULL RETURNING id",
            (new_hash, account_id, expected_hash),
        )
        return row is not None

    def anonymise_passenger(self, account_id: uuid.UUID, deleted_at: datetime) -> bool:
        """Clear the personal fields of an active passenger; True if this call deleted it.

        The row lock of the UPDATE makes a concurrent second call wait and then match no row, so
        exactly one caller sees True (TD-006).
        """
        row = self._one(
            "UPDATE accounts SET email = NULL, password_hash = NULL, display_name = NULL,"
            " deleted_at = %s WHERE id = %s AND role = 'passenger' AND deleted_at IS NULL"
            " RETURNING id",
            (deleted_at, account_id),
        )
        return row is not None

    def status(self, account_id: uuid.UUID) -> tuple[str, bool] | None:
        """(role, deleted) of the account, or None when no row has this id."""
        row = self._one(
            "SELECT role, deleted_at IS NOT NULL AS deleted FROM accounts WHERE id = %s",
            (account_id,),
        )
        return (row["role"], row["deleted"]) if row else None
