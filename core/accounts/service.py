"""Account rules (FR-ACC-01..05): no HTTP, no SQL."""

import uuid
from datetime import datetime
from typing import Any, Protocol

from core.accounts import passwords
from core.accounts.model import (
    Account,
    AccountGone,
    CurrentPasswordIncorrect,
    EmailBelongsToNonStaff,
    InvalidCredentials,
    PasswordUnchanged,
    StaffAccountNotDeletable,
)
from core.accounts.tokens import TokenIssuer
from core.audit.log import AuditRecorder
from platform_common.auth import Clock
from platform_common.events import event_envelope
from platform_common.runtime import utc_instant

PASSENGER = "passenger"
STAFF = "staff"
ACCOUNT_DELETED = "core.account.deleted"


class AccountStore(Protocol):
    def insert(
        self, email: str, password_hash: str, display_name: str, role: str, created_at: datetime
    ) -> Account: ...

    def find_credentials(self, email: str) -> tuple[Account, str] | None: ...

    def find_active(self, account_id: uuid.UUID) -> Account | None: ...

    def update_display_name(self, account_id: uuid.UUID, display_name: str) -> Account | None: ...

    def find_password_hash(self, account_id: uuid.UUID) -> str | None: ...

    def replace_password_hash(
        self, account_id: uuid.UUID, expected_hash: str, new_hash: str
    ) -> bool: ...

    def anonymise_passenger(self, account_id: uuid.UUID, deleted_at: datetime) -> bool: ...

    def status(self, account_id: uuid.UUID) -> tuple[str, bool] | None: ...

    def list_active(self, role: str) -> list[Account]: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


class AccountService:
    def __init__(
        self,
        store: AccountStore,
        clock: Clock,
        outbox: EventOutbox | None = None,
        audit: AuditRecorder | None = None,
    ):
        # Only staff creation is audited: a passenger's own actions are not staff changes.
        self.store = store
        self.clock = clock
        self.outbox = outbox
        self.audit = audit

    def register(self, email: str, password: str, display_name: str) -> Account:
        """Create a passenger; registration never creates staff (FR-ACC-01)."""
        return self.create(email, password, display_name, PASSENGER)

    def create(self, email: str, password: str, display_name: str, role: str) -> Account:
        return self.store.insert(
            email, passwords.hash_password(password), display_name, role, self.clock()
        )

    def create_staff(
        self, email: str, password: str, display_name: str, correlation_id: str
    ) -> Account:
        """Staff create a staff account (TD-002, TD-007 of add-staff-account-creation).

        No lookup first: the unique email index answers every taken email, a passenger's included,
        with EmailAlreadyRegistered, so nobody is promoted and a concurrent duplicate loses alike.
        """
        assert self.audit is not None
        account = self.create(email, password, display_name, STAFF)
        # TD-005: entries are never deleted, so the snapshot holds no email or name to erase later.
        snapshot = {
            "account_id": str(account.account_id),
            "role": account.role,
            "created_at": utc_instant(account.created_at),
        }
        self.audit.record(
            "account", account.account_id, "created", snapshot, account.created_at, correlation_id
        )
        return account

    def list_staff(self) -> list[Account]:
        return self.store.list_active(STAFF)

    def ensure_staff(self, email: str, password: str) -> bool:
        """Create the first staff account; True if created, False if it already existed (TD-007)."""
        found = self.store.find_credentials(email)
        if found is None:
            self.create(email, password, "Staff", STAFF)
            return True
        if found[0].role != STAFF:
            raise EmailBelongsToNonStaff()
        return False

    def login(self, email: str, password: str, issuer: TokenIssuer) -> str:
        found = self.store.find_credentials(email)
        account, password_hash = found if found else (None, None)
        # Always one argon2id check, so an unknown email costs as much as a wrong password (TD-004).
        if not passwords.verify_password(password_hash, password) or account is None:
            raise InvalidCredentials()
        return issuer.issue(account.account_id, account.role, self.clock())

    def get_own(self, account_id: uuid.UUID) -> Account:
        account = self.store.find_active(account_id)
        if account is None:
            raise AccountGone()
        return account

    def update_own(self, account_id: uuid.UUID, display_name: str) -> Account:
        account = self.store.update_display_name(account_id, display_name)
        if account is None:
            raise AccountGone()
        return account

    def change_password(
        self, account_id: uuid.UUID, current_password: str, new_password: str
    ) -> None:
        """Replace the own password if `current_password` matches and `new_password` differs from
        it (add-password-change TD-001, TD-003).

        Both argon2id runs happen before the guarded UPDATE, so no row lock is held while hashing.
        Losing a race to a concurrent change is answered like a wrong current password, because
        the password the caller sent is no longer the stored one. Not idempotent (TD-004).
        """
        current_hash = self.store.find_password_hash(account_id)
        if current_hash is None:
            raise AccountGone()
        if not passwords.verify_password(current_hash, current_password):
            raise CurrentPasswordIncorrect()
        # Only after the check: a verified current_password is the stored password, so comparing the
        # two fields needs no second argon2id run, and a wrong one is still reported first (TD-001).
        if new_password == current_password:
            raise PasswordUnchanged()
        new_hash = passwords.hash_password(new_password)
        if not self.store.replace_password_hash(account_id, current_hash, new_hash):
            raise CurrentPasswordIncorrect()

    def delete_own(self, account_id: uuid.UUID, correlation_id: str) -> None:
        """Anonymise a passenger and append core.account.deleted in the same transaction (TD-006).

        Idempotent: an already deleted account is a success without a second event.
        """
        deleted_at = self.clock()
        if self.store.anonymise_passenger(account_id, deleted_at):
            assert self.outbox is not None
            self.outbox.append(
                event_envelope(
                    ACCOUNT_DELETED,
                    {"account_id": str(account_id)},
                    correlation_id,
                    producer="core",
                    occurred_at=deleted_at,
                )
            )
            return
        status = self.store.status(account_id)
        if status is None:
            raise AccountGone()
        role, deleted = status
        if not deleted and role == STAFF:
            raise StaffAccountNotDeletable()
