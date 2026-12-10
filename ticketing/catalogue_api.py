import json
from decimal import Decimal, InvalidOperation
from functools import partial
from uuid import UUID

from flask import Blueprint, current_app, g, request

from platform_common.auth import require_auth
from platform_common.runtime import ConfigurationError
from ticketing.catalogue import (
    CatalogueService,
    InvalidInput,
    UnknownType,
    validate_terms,
)
from ticketing.catalogue_repository import catalogue_read_transaction, catalogue_transaction
from ticketing.http_api import register_error_handlers

catalogue = Blueprint("catalogue", __name__, url_prefix="/api/v1")
register_error_handlers(catalogue)


def service():
    database_url = current_app.config.get("TICKETING_DATABASE_URL")
    if not database_url:
        raise ConfigurationError("Required environment variable TICKETING_DATABASE_URL is missing")
    return CatalogueService(partial(catalogue_transaction, database_url))


def read_service():
    pool = current_app.extensions.get("ticketing.catalogue_pool")
    if pool is None:
        raise ConfigurationError("Required environment variable TICKETING_DATABASE_URL is missing")
    return CatalogueService(partial(catalogue_read_transaction, pool))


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
    return read_service().available()


@catalogue.get("/ticket-types/<type_id>")
def get_type(type_id):
    return read_service().detail(identifier(type_id))


@catalogue.get("/admin/ticket-types")
@require_auth("staff")
def list_staff_types():
    values = request.args.getlist("active")
    if not values:
        return read_service().staff_types(None)
    if len(values) != 1 or values[0] not in ("true", "false"):
        raise InvalidInput("Specify active once as true or false.")
    return read_service().staff_types(values[0] == "true")


@catalogue.post("/admin/ticket-types")
@require_auth("staff")
def create_type():
    key = request.headers.get("Idempotency-Key")
    if not key:
        raise InvalidInput("A creation request key is required.")
    terms = request_terms()
    return service().create(g.principal.account_id, key, terms), 201


@catalogue.put("/admin/ticket-types/<type_id>")
@require_auth("staff")
def replace_type(type_id):
    type_uuid, terms = identifier(type_id), request_terms()
    return service().replace(type_uuid, terms)
