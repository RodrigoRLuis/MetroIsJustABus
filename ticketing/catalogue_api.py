import json
from decimal import Decimal, InvalidOperation
from functools import partial
from uuid import UUID

import jwt
import psycopg
from flask import Blueprint, current_app, request

from platform_common.runtime import error_response
from ticketing.catalogue import (
    CatalogueService,
    InvalidInput,
    KeyConflict,
    UnknownType,
    validate_terms,
)
from ticketing.catalogue_repository import catalogue_transaction
from ticketing.purchase_repository import purchase_transaction
from ticketing.purchases import PurchaseIncomplete, PurchaseService, TypeUnavailable

catalogue = Blueprint("catalogue", __name__, url_prefix="/api/v1")
CLAIMS = {"sub", "role", "iss", "aud", "iat", "exp"}


class WrongRole(Exception):
    pass


def verified_subject(required_role):
    auth = request.authorization
    if not auth or auth.type.lower() != "bearer" or not auth.token:
        raise jwt.InvalidTokenError()
    public_key = current_app.config.get("JWT_PUBLIC_KEY")
    if not public_key:
        raise jwt.InvalidTokenError()
    claims = jwt.decode(
        auth.token,
        public_key,
        algorithms=["RS256"],
        issuer="core",
        audience="metroisjustabus",
        options={
            "require": sorted(CLAIMS),
            "strict_aud": True,
        },
    )
    # Core's claims contract also fixes the lifetime and shape of a verified token.
    issued, expires = claims["iat"], claims["exp"]
    if (
        claims.keys() != CLAIMS
        or type(issued) is not int
        or type(expires) is not int
        or issued < 0
        or expires - issued != 1800
    ):
        raise jwt.InvalidTokenError()
    try:
        subject = UUID(claims["sub"])
    except (ValueError, TypeError, AttributeError) as error:
        raise jwt.InvalidTokenError() from error
    if str(subject) != claims["sub"]:
        raise jwt.InvalidTokenError()
    if claims["role"] not in ("passenger", "staff"):
        raise jwt.InvalidTokenError()
    if claims["role"] != required_role:
        raise WrongRole(required_role)
    return subject


def service():
    return CatalogueService(
        partial(catalogue_transaction, current_app.config["TICKETING_DATABASE_URL"])
    )


def request_terms():
    if not request.is_json:
        raise InvalidInput("A JSON configuration is required.")
    try:
        body = json.loads(request.get_data(), parse_float=Decimal)
    except (ValueError, InvalidOperation, RecursionError) as error:
        raise InvalidInput("Invalid JSON configuration.") from error
    return validate_terms(body)


def identifier(value):
    try:
        parsed = UUID(value)
        if str(parsed) == value.lower():
            return parsed
    except ValueError:
        pass
    raise UnknownType


@catalogue.get("/ticket-types")
def list_types():
    return service().available()


@catalogue.get("/ticket-types/<type_id>")
def get_type(type_id):
    return service().detail(identifier(type_id))


@catalogue.post("/admin/ticket-types")
def create_type():
    staff_id = verified_subject("staff")
    key = request.headers.get("Idempotency-Key")
    if not key:
        raise InvalidInput("A creation request key is required.")
    terms = request_terms()
    return service().create(staff_id, key, terms), 201


@catalogue.put("/admin/ticket-types/<type_id>")
def replace_type(type_id):
    verified_subject("staff")
    return service().replace(identifier(type_id), request_terms())


@catalogue.errorhandler(InvalidInput)
def invalid(error):
    return error_response("INVALID_INPUT", str(error), 400)


@catalogue.errorhandler(jwt.InvalidTokenError)
@catalogue.errorhandler(jwt.InvalidKeyError)
def unauthorized(error):
    return error_response("AUTHENTICATION_REQUIRED", "A valid access token is required.", 401)


@catalogue.post("/purchases")
def purchase():
    account = verified_subject("passenger")
    key = request.headers.get("Idempotency-Key")
    if not key or any(c in key for c in "\x00\r\n"):
        raise InvalidInput("A purchase request key is required.")
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) != {"ticket_type_id"}:
        raise InvalidInput("Specify a ticket type identifier.")
    value = body["ticket_type_id"]
    try:
        if not isinstance(value, str):
            raise ValueError
        type_id = UUID(value)
        if str(type_id) != value.lower():
            raise ValueError
    except ValueError as error:
        raise InvalidInput("Invalid ticket type identifier.") from error
    config = current_app.config
    purchases = PurchaseService(
        partial(purchase_transaction, config["TICKETING_DATABASE_URL"]),
        config["PAYMENT_SIMULATOR"],
        config["PURCHASE_CLOCK"],
    )
    result = purchases.buy(account, key, type_id)
    if result is None:
        return error_response("PAYMENT_DECLINED", "Simulated payment declined", 422)
    return result, 201


@catalogue.errorhandler(TypeUnavailable)
def type_unavailable(error):
    return error_response("TICKET_TYPE_UNAVAILABLE", "Ticket type unavailable for purchase.", 422)


@catalogue.errorhandler(WrongRole)
def forbidden(error):
    return error_response("FORBIDDEN", f"{str(error).capitalize()} access is required.", 403)


@catalogue.errorhandler(KeyConflict)
def conflict(error):
    return error_response("IDEMPOTENCY_CONFLICT", "The key identifies another request.", 409)


@catalogue.errorhandler(UnknownType)
def missing(error):
    return error_response("NOT_FOUND", "Ticket type unavailable.", 404)


@catalogue.errorhandler(psycopg.OperationalError)
@catalogue.errorhandler(PurchaseIncomplete)
def unavailable(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Ticketing database unavailable.", 503)
