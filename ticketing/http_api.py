import psycopg
from flask import Blueprint

from platform_common.runtime import error_response
from ticketing.catalogue import InvalidInput, KeyConflict, UnknownType


def register_error_handlers(blueprint: Blueprint) -> None:
    blueprint.register_error_handler(InvalidInput, invalid)
    blueprint.register_error_handler(KeyConflict, conflict)
    blueprint.register_error_handler(UnknownType, missing)
    blueprint.register_error_handler(psycopg.OperationalError, unavailable)


def invalid(error):
    return error_response("INVALID_INPUT", str(error), 400)


def conflict(error):
    return error_response("IDEMPOTENCY_CONFLICT", "The key identifies another request.", 409)


def missing(error):
    return error_response("NOT_FOUND", "Ticket type unavailable.", 404)


def unavailable(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Ticketing database unavailable.", 503)
