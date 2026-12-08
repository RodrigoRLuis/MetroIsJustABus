"""Create the first staff account: `python -m core.accounts.bootstrap_staff` (FR-ACC-04, TD-007).

Reads STAFF_BOOTSTRAP_EMAIL and STAFF_BOOTSTRAP_PASSWORD from the environment, never from arguments,
which would show up in process lists and shell history. Connects as the application user
(CORE_DATABASE_URL). Run once per environment; running it again changes nothing. It never promotes
an existing account to staff.
"""

import os
import sys
from collections.abc import Mapping

from core.accounts.api import EMAIL_MAX, EMAIL_PATTERN, PASSWORD_MAX, PASSWORD_MIN
from core.accounts.model import EmailAlreadyRegistered, EmailBelongsToNonStaff
from core.accounts.repository import AccountRepository
from core.accounts.service import AccountService
from core.database import DependencyUnavailable, connect
from platform_common.auth import Clock, utc_clock

EMAIL_VARIABLE = "STAFF_BOOTSTRAP_EMAIL"
PASSWORD_VARIABLE = "STAFF_BOOTSTRAP_PASSWORD"
DATABASE_VARIABLE = "CORE_DATABASE_URL"
PLACEHOLDER_PREFIX = "replace-with-"

OK, FAILED, MISCONFIGURED = 0, 1, 2


def fail(message: str, code: int) -> int:
    print(f"bootstrap_staff: {message}", file=sys.stderr)
    return code


def main(environ: Mapping[str, str] = os.environ, clock: Clock = utc_clock) -> int:
    for name in (EMAIL_VARIABLE, PASSWORD_VARIABLE, DATABASE_VARIABLE):
        if not environ.get(name):
            return fail(f"required environment variable {name} is missing", MISCONFIGURED)
    email, password = environ[EMAIL_VARIABLE], environ[PASSWORD_VARIABLE]
    # Same rules as registration (core-v1.yaml AccountRegistration); values are never printed.
    if len(email) > EMAIL_MAX or not EMAIL_PATTERN.match(email):
        return fail(f"{EMAIL_VARIABLE} is not an email address", MISCONFIGURED)
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        return fail(
            f"{PASSWORD_VARIABLE} must have {PASSWORD_MIN} to {PASSWORD_MAX} characters",
            MISCONFIGURED,
        )
    # A .env copied from .env.example would otherwise create a staff account whose password is
    # public in git (NFR-SEC-02); TD-009 rejects the placeholder signing key for the same reason.
    if password.startswith(PLACEHOLDER_PREFIX):
        return fail(f"{PASSWORD_VARIABLE} is still the .env.example placeholder", MISCONFIGURED)

    try:
        with connect(environ[DATABASE_VARIABLE]) as connection:
            service = AccountService(AccountRepository(connection), clock)
            created = service.ensure_staff(email, password)
    except EmailBelongsToNonStaff:
        return fail("the email belongs to a non-staff account; nothing was changed", FAILED)
    except EmailAlreadyRegistered:
        # Another run created the account between the lookup and the insert.
        return fail("the email was registered concurrently; run the command again", FAILED)
    except DependencyUnavailable as error:
        return fail(str(error), FAILED)

    print("Staff account created." if created else "Staff account already exists; nothing changed.")
    return OK


if __name__ == "__main__":
    sys.exit(main())
