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

catalogue = Blueprint("catalogue", __name__, url_prefix="/api/v1")
CLAIMS = {"sub", "role", "iss", "aud", "iat", "exp"}


class StaffRequired(Exception):
    pass


def staff_subject():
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
    if claims["role"] == "passenger":
        raise StaffRequired
    if claims["role"] != "staff":
        raise jwt.InvalidTokenError()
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
    staff_id = staff_subject()
    key = request.headers.get("Idempotency-Key")
    if not key:
        raise InvalidInput("A creation request key is required.")
    terms = request_terms()
    return service().create(staff_id, key, terms), 201


@catalogue.put("/admin/ticket-types/<type_id>")
def replace_type(type_id):
    staff_subject()
    return service().replace(identifier(type_id), request_terms())


@catalogue.errorhandler(InvalidInput)
def invalid(error):
    return error_response("INVALID_INPUT", str(error), 400)


@catalogue.errorhandler(jwt.InvalidTokenError)
@catalogue.errorhandler(jwt.InvalidKeyError)
def unauthorized(error):
    return error_response("AUTHENTICATION_REQUIRED", "A valid access token is required.", 401)


@catalogue.errorhandler(StaffRequired)
def forbidden(error):
    return error_response("FORBIDDEN", "Staff access is required.", 403)


@catalogue.errorhandler(KeyConflict)
def conflict(error):
    return error_response("IDEMPOTENCY_CONFLICT", "The key identifies another request.", 409)


@catalogue.errorhandler(UnknownType)
def missing(error):
    return error_response("NOT_FOUND", "Ticket type unavailable.", 404)


@catalogue.errorhandler(psycopg.OperationalError)
def unavailable(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Ticketing database unavailable.", 503)
