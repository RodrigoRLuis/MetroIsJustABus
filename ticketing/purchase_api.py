from functools import partial
from uuid import UUID

from flask import Blueprint, current_app, g, request

from platform_common.auth import require_auth
from platform_common.runtime import error_response
from ticketing.catalogue import InvalidInput
from ticketing.http_api import register_error_handlers
from ticketing.purchase_repository import purchase_transaction
from ticketing.purchases import (
    PurchaseCancelled,
    PurchaseIncomplete,
    PurchaseService,
    TypeUnavailable,
)

purchases = Blueprint("purchases", __name__, url_prefix="/api/v1")
register_error_handlers(purchases)


@purchases.post("/purchases")
@require_auth("passenger")
def purchase():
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
    service = PurchaseService(
        partial(purchase_transaction, config["TICKETING_DATABASE_URL"]),
        config["PAYMENT_SIMULATOR"],
        config["PURCHASE_CLOCK"],
    )
    result = service.buy(g.principal.account_id, key, type_id)
    if result is None:
        return error_response("PAYMENT_DECLINED", "Simulated payment declined", 422)
    return result, 201


@purchases.errorhandler(TypeUnavailable)
def type_unavailable(error):
    return error_response("TICKET_TYPE_UNAVAILABLE", "Ticket type unavailable for purchase.", 422)


@purchases.errorhandler(PurchaseIncomplete)
def reconciliation_required(error):
    return error_response(
        "PURCHASE_RECONCILIATION_REQUIRED", "The purchase requires manual reconciliation", 503
    )


@purchases.errorhandler(PurchaseCancelled)
def cancelled(error):
    return error_response("PURCHASE_CANCELLED", "The incomplete purchase was cancelled", 422)
