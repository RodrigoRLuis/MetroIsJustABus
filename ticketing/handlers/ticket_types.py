"""Thin HTTP adapters. A management blueprint requires an actual principal verifier."""

from functools import wraps

from flask import Blueprint, jsonify, request
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from platform_common.runtime import error_response
from ticketing.domain.ticket_types import InvalidRequest, TicketTypeError

ERROR_STATUS = {
    "INVALID_REQUEST": 400,
    "INVALID_TICKET_TYPE": 422,
    "TICKET_TYPE_NOT_FOUND": 404,
    "TICKET_TYPE_NAME_CONFLICT": 409,
    "TICKET_TYPE_VERSION_CONFLICT": 409,
    "IDEMPOTENCY_KEY_CONFLICT": 409,
    "TICKETING_DATABASE_UNAVAILABLE": 503,
}


def errors(blueprint):
    @blueprint.errorhandler(TicketTypeError)
    def ticket_type_error(error):
        return error_response(error.code, error.message, ERROR_STATUS[error.code])

    for exception in (BadRequest, RequestEntityTooLarge, UnsupportedMediaType):
        blueprint.register_error_handler(
            exception, lambda error: error_response("INVALID_REQUEST", "Invalid request", 400)
        )


def query(*, public=True, detail=False):
    allowed = set() if detail else {"limit", "offset"}
    if not public and not detail:
        allowed.add("is_active")
    if set(request.args) - allowed or any(len(request.args.getlist(k)) != 1 for k in request.args):
        raise InvalidRequest()
    if detail:
        return {}
    result = {}
    for name, default in (("limit", 20), ("offset", 0)):
        value = request.args.get(name)
        if value is not None and (not value.isascii() or not value.isdecimal() or len(value) > 10):
            raise InvalidRequest()
        result[name] = default if value is None else int(value)
    if "is_active" in request.args:
        value = request.args["is_active"]
        if value not in ("true", "false"):
            raise InvalidRequest()
        result["is_active"] = value == "true"
    return result


def payload():
    # Bound reads independently of Content-Length, including chunked request bodies.
    request.max_content_length = 65536
    if not request.is_json:
        raise InvalidRequest()
    return request.get_json()


def public_blueprint(service):
    blueprint = Blueprint("ticket_types_public", __name__)
    errors(blueprint)

    @blueprint.get("/api/v1/ticket-types")
    def list_available():
        return jsonify(service().list(**query()))

    @blueprint.get("/api/v1/ticket-types/<ticket_type_id>")
    def get_available(ticket_type_id):
        query(detail=True)
        return jsonify(service().get(ticket_type_id))

    return blueprint


def admin_blueprint(service, verify_principal):
    """Compose only with a trusted verifier; JWT profile integration remains separate.

    The verifier returns None for invalid credentials, or an object with role and
    scope attributes after cryptographic verification. Test verifiers live only
    in tests; there is no header-role or environment-based bypass.
    """
    if not callable(verify_principal):
        raise TypeError("Management endpoints require a principal verifier")
    blueprint = Blueprint("ticket_types_admin", __name__)
    errors(blueprint)

    def staff(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            principal = verify_principal(request.headers.get("Authorization"))
            if principal is None:
                body, status = error_response(
                    "AUTHENTICATION_REQUIRED", "Authentication required", 401
                )
                return body, status, {"WWW-Authenticate": "Bearer"}
            if principal.role != "staff":
                return error_response("STAFF_ROLE_REQUIRED", "Staff role required", 403)
            return function(principal, *args, **kwargs)

        return guarded

    @blueprint.get("/api/v1/admin/ticket-types")
    @staff
    def list_admin(principal):
        return jsonify(service().list(public=False, **query(public=False)))

    @blueprint.get("/api/v1/admin/ticket-types/<ticket_type_id>")
    @staff
    def get_admin(principal, ticket_type_id):
        query(public=False, detail=True)
        return jsonify(service().get(ticket_type_id, public=False))

    @blueprint.post("/api/v1/admin/ticket-types")
    @staff
    def create(principal):
        query(detail=True)
        body, location = service().create(
            payload(), principal.scope, request.headers.get("Idempotency-Key")
        )
        return jsonify(body), 201, {"Location": location}

    @blueprint.put("/api/v1/admin/ticket-types/<ticket_type_id>")
    @staff
    def replace(principal, ticket_type_id):
        query(detail=True)
        return jsonify(service().replace(ticket_type_id, payload()))

    return blueprint
