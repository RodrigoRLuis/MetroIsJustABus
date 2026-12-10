"""Value types and outcomes shared by the account service and repository."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Account:
    account_id: uuid.UUID
    email: str
    display_name: str | None
    role: str
    created_at: datetime


class EmailAlreadyRegistered(Exception):
    """Another active account has this email, compared case-insensitively (409)."""


class InvalidCredentials(Exception):
    """Unknown email, deleted account or wrong password; deliberately alike (401, TD-004)."""


class AccountGone(Exception):
    """The token's account no longer exists or was deleted (401, TD-005)."""


class StaffAccountNotDeletable(Exception):
    """Staff accounts are not deleted through DELETE /accounts/me (403, TD-006)."""


class EmailBelongsToNonStaff(Exception):
    """The staff bootstrap email is a passenger's; accounts are never promoted (TD-007)."""


class CurrentPasswordIncorrect(Exception):
    """The sent current password is not the stored one, or a concurrent change replaced it first
    (422, add-password-change TD-002, TD-003). Carries no data, so no password reaches a log."""


class PasswordUnchanged(Exception):
    """The verified current password was sent again as the new one, so nothing would change
    (422, add-password-change TD-001). Carries no data, so no password reaches a log."""
