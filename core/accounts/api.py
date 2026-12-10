"""HTTP handlers for /api/v1/accounts, /api/v1/admin/accounts and /api/v1/sessions: validate input,
check the token, call the service, map results and errors. Bodies follow
contracts/openapi/core-v1.yaml."""

import logging
import re
import uuid
from collections.abc import Callable
from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from core.accounts.model import (
    Account,
    AccountGone,
    CurrentPasswordIncorrect,
    EmailAlreadyRegistered,
    InvalidCredentials,
    PasswordUnchanged,
    StaffAccountNotDeletable,
)
from core.accounts.repository import AccountRepository
from core.accounts.service import PASSENGER, STAFF, AccountService
from core.audit.log import AuditLog
from core.database import connect
from core.outbox import Outbox
from platform_common.auth import TOKEN_LIFETIME_SECONDS, require_auth, unauthenticated
from platform_common.runtime import error_response, required_env, utc_instant

# One @, no whitespace, a dot in the domain: catches obvious mistakes without an RFC 5322 parser.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
EMAIL_MAX = 320
PASSWORD_MIN, PASSWORD_MAX = 12, 200
DISPLAY_NAME_MIN, DISPLAY_NAME_MAX = 1, 100

blueprint = Blueprint("accounts", __name__)
logger = logging.getLogger("core.accounts")


class RequestInvalid(ValueError):
    """The request body is malformed; answered with 400 VALIDATION_ERROR."""


def text(minimum: int, maximum: int) -> Callable[[str, Any], str]:
    def check(name: str, value: Any) -> str:
        if not isinstance(value, str) or not minimum <= len(value) <= maximum:
            raise RequestInvalid(f"{name} must be a string of {minimum} to {maximum} characters.")
        return value

    return check


def email(name: str, value: Any) -> str:
    if not isinstance(value, str) or len(value) > EMAIL_MAX or not EMAIL_PATTERN.match(value):
        raise RequestInvalid(f"{name} must be an email address.")
    return value


def body(fields: dict[str, Callable[[str, Any], Any]], required: set[str]) -> dict[str, Any]:
    """Validate a JSON object body: known fields only, required ones present, not empty."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise RequestInvalid("The body must be a JSON object.")
    unknown = sorted(set(payload) - set(fields))
    if unknown:
        raise RequestInvalid(f"Unknown or read-only fields: {', '.join(unknown)}.")
    missing = sorted(required - set(payload))
    if missing:
        raise RequestInvalid(f"Missing fields: {', '.join(missing)}.")
    if not payload:
        raise RequestInvalid("The body must contain at least one field.")
    return {name: fields[name](name, value) for name, value in payload.items()}


def database_url() -> str:
    return current_app.config.get("CORE_DATABASE_URL") or required_env("CORE_DATABASE_URL")


def service(connection: Any, actor: uuid.UUID | None = None) -> AccountService:
    # The audit entry goes on the same connection, so the account and its entry commit together.
    return AccountService(
        AccountRepository(connection),
        current_app.extensions["core.clock"],
        Outbox(connection),
        AuditLog(connection, actor) if actor is not None else None,
    )


def log(message: str, account_id: uuid.UUID | None = None) -> None:
    # Account ids only: emails, names, passwords, hashes and tokens never reach a log (NFR-SEC-06).
    suffix = f" account_id={account_id}" if account_id else ""
    logger.info(
        message + suffix, extra={"component": "core", "correlation_id": g.correlation_id}
    )


def account_json(account: Account) -> dict[str, Any]:
    return {
        "account_id": str(account.account_id),
        "email": account.email,
        "display_name": account.display_name,
        "role": account.role,
        "created_at": utc_instant(account.created_at),
    }


def new_account_fields() -> dict[str, Any]:
    """The body of a registration, also used by staff creating staff (TD-001 of
    add-staff-account-creation): a role field is unknown, so it is rejected."""
    return body(
        {
            "email": email,
            "password": text(PASSWORD_MIN, PASSWORD_MAX),
            "display_name": text(DISPLAY_NAME_MIN, DISPLAY_NAME_MAX),
        },
        required={"email", "password", "display_name"},
    )


@blueprint.post("/api/v1/accounts")
def register_account() -> Any:
    fields = new_account_fields()
    with connect(database_url()) as connection:
        account = service(connection).register(**fields)
    log("Account registered", account.account_id)
    return jsonify(account_json(account)), 201


@blueprint.post("/api/v1/admin/accounts")
@require_auth(role=STAFF)
def create_staff_account() -> Any:
    fields = new_account_fields()
    actor = g.principal.account_id
    with connect(database_url()) as connection:
        account = service(connection, actor).create_staff(**fields, correlation_id=g.correlation_id)
    log(f"Staff account created actor_account_id={actor}", account.account_id)
    return jsonify(account_json(account)), 201


@blueprint.get("/api/v1/admin/accounts")
@require_auth(role=STAFF)
def list_staff_accounts() -> Any:
    # TD-004: only staff may be listed, so the endpoint can never expose passengers' emails.
    if request.args.get("role") != STAFF:
        raise RequestInvalid("role is required and must be staff.")
    with connect(database_url()) as connection:
        accounts = service(connection).list_staff()
    return jsonify({"items": [account_json(account) for account in accounts]})


@blueprint.post("/api/v1/sessions")
def create_session() -> Any:
    fields = body(
        {"email": email, "password": text(1, PASSWORD_MAX)}, required={"email", "password"}
    )
    with connect(database_url()) as connection:
        token = service(connection).login(
            fields["email"], fields["password"], current_app.extensions["core.token_issuer"]
        )
    log("Login succeeded")
    return jsonify(
        {"access_token": token, "token_type": "Bearer", "expires_in": TOKEN_LIFETIME_SECONDS}
    )


@blueprint.get("/api/v1/accounts/me")
@require_auth()
def get_own_account() -> Any:
    with connect(database_url()) as connection:
        account = service(connection).get_own(g.principal.account_id)
    return jsonify(account_json(account))


@blueprint.patch("/api/v1/accounts/me")
@require_auth()
def update_own_account() -> Any:
    fields = body({"display_name": text(DISPLAY_NAME_MIN, DISPLAY_NAME_MAX)}, required=set())
    with connect(database_url()) as connection:
        account = service(connection).update_own(g.principal.account_id, fields["display_name"])
    return jsonify(account_json(account))


@blueprint.delete("/api/v1/accounts/me")
@require_auth(role=PASSENGER)
def delete_own_account() -> Any:
    with connect(database_url()) as connection:
        service(connection).delete_own(g.principal.account_id, g.correlation_id)
    logger.info(
        f"Account deletion requested account_id={g.principal.account_id}",
        extra={"component": "core", "correlation_id": g.correlation_id},
    )
    return "", 204


@blueprint.post("/api/v1/accounts/me/password")
@require_auth()
def change_own_password() -> Any:
    # Same bounds as login (current) and registration (new); add-password-change TD-001.
    fields = body(
        {
            "current_password": text(1, PASSWORD_MAX),
            "new_password": text(PASSWORD_MIN, PASSWORD_MAX),
        },
        required={"current_password", "new_password"},
    )
    with connect(database_url()) as connection:
        service(connection).change_password(
            g.principal.account_id, fields["current_password"], fields["new_password"]
        )
    log("Password changed", g.principal.account_id)
    return "", 204


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(EmailAlreadyRegistered)
def email_already_registered(error: EmailAlreadyRegistered) -> Any:
    return error_response("EMAIL_ALREADY_REGISTERED", "An account with this email exists.", 409)


@blueprint.errorhandler(InvalidCredentials)
def invalid_credentials(error: InvalidCredentials) -> Any:
    log("Login failed")
    return error_response("INVALID_CREDENTIALS", "Email or password is wrong.", 401)


@blueprint.errorhandler(CurrentPasswordIncorrect)
def current_password_incorrect(error: CurrentPasswordIncorrect) -> Any:
    # 422, not 401: the token is valid, and a 401 would sign the user out (add-password-change
    # TD-002). One message for every wrong value.
    log("Password change refused", g.principal.account_id)
    return error_response("CURRENT_PASSWORD_INCORRECT", "The current password is wrong.", 422)


@blueprint.errorhandler(PasswordUnchanged)
def password_unchanged(error: PasswordUnchanged) -> Any:
    # 422: the body is valid on its own; the rule depends on the stored password (TD-001).
    log("Password change refused", g.principal.account_id)
    return error_response(
        "PASSWORD_UNCHANGED", "The new password is the same as the current one.", 422
    )


@blueprint.errorhandler(AccountGone)
def account_gone(error: AccountGone) -> Any:
    return unauthenticated()


@blueprint.errorhandler(StaffAccountNotDeletable)
def staff_not_deletable(error: StaffAccountNotDeletable) -> Any:
    return error_response("FORBIDDEN", "Staff accounts cannot be deleted this way.", 403)
