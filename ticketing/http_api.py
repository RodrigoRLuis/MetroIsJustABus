from uuid import UUID

import jwt
import psycopg
from flask import Blueprint, current_app, request

from platform_common.runtime import error_response
from ticketing.catalogue import InvalidInput, KeyConflict, UnknownType


def register_error_handlers(blueprint: Blueprint) -> None:
    blueprint.register_error_handler(InvalidInput, invalid)
    blueprint.register_error_handler(jwt.InvalidTokenError, unauthorized)
    blueprint.register_error_handler(jwt.InvalidKeyError, unauthorized)
    blueprint.register_error_handler(WrongRole, forbidden)
    blueprint.register_error_handler(KeyConflict, conflict)
    blueprint.register_error_handler(UnknownType, missing)
    blueprint.register_error_handler(psycopg.OperationalError, unavailable)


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


def invalid(error):
    return error_response("INVALID_INPUT", str(error), 400)


def unauthorized(error):
    return error_response("AUTHENTICATION_REQUIRED", "A valid access token is required.", 401)


def forbidden(error):
    return error_response("FORBIDDEN", f"{str(error).capitalize()} access is required.", 403)


def conflict(error):
    return error_response("IDEMPOTENCY_CONFLICT", "The key identifies another request.", 409)


def missing(error):
    return error_response("NOT_FOUND", "Ticket type unavailable.", 404)


def unavailable(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Ticketing database unavailable.", 503)
