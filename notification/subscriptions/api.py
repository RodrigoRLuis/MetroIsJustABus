"""HTTP handlers for subscriptions, notification preferences (TD-008, TD-010) and time windows
(add-notification-time-windows TD-001).

Every route verifies the passenger's token first, then validates every input, and only then opens
the database, so an unauthenticated or malformed request never reaches the data. The account always
comes from the token, never from the request.
"""

from typing import Any

from flask import Blueprint, g, jsonify, request

from notification.api_support import RequestInvalid, database_url, parse_uuid
from notification.subscriptions.repository import SubscriptionRepository
from notification.subscriptions.service import (
    EVENT_TYPES,
    SUBSCRIPTION_LIMIT,
    TARGET_TYPES,
    SubscriptionAlreadyExists,
    SubscriptionLimitReached,
    SubscriptionNotFound,
    SubscriptionService,
)
from notification.subscriptions.windows import WindowInvalid, parse_windows
from platform_common.auth import require_auth
from platform_common.db import connect
from platform_common.runtime import error_response

blueprint = Blueprint("subscriptions", __name__)


def json_object(fields: set[str]) -> dict[str, Any]:
    """The JSON body, which must be an object with exactly these fields."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise RequestInvalid("The body must be a JSON object.")
    missing, unknown = sorted(fields - set(body)), sorted(set(body) - fields)
    if missing:
        raise RequestInvalid(f"{missing[0]} is required.")
    if unknown:
        raise RequestInvalid(f"{unknown[0]} is not a known field.")
    return body


def parse_target_type(value: Any) -> str:
    if not isinstance(value, str) or value not in TARGET_TYPES:
        raise RequestInvalid(f"target_type must be one of {', '.join(TARGET_TYPES)}.")
    return value


def parse_event_types(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise RequestInvalid("event_types must be a list.")
    for item in value:
        if not isinstance(item, str) or item not in EVENT_TYPES:
            raise RequestInvalid(f"event_types may contain only {', '.join(EVENT_TYPES)}.")
    if len(set(value)) != len(value):
        raise RequestInvalid("event_types must not repeat a type.")
    return value


def service(connection: Any) -> SubscriptionService:
    return SubscriptionService(SubscriptionRepository(connection))


@blueprint.get("/api/v1/subscriptions")
@require_auth("passenger")
def list_subscriptions() -> Any:
    with connect(database_url(), "notification") as connection:
        items = service(connection).list_subscriptions(g.principal.account_id)
    return jsonify({"items": items})


@blueprint.post("/api/v1/subscriptions")
@require_auth("passenger")
def create_subscription() -> Any:
    body = json_object({"target_type", "target_id"})
    target_type = parse_target_type(body["target_type"])
    target_id = parse_uuid("target_id", body["target_id"])
    with connect(database_url(), "notification") as connection:
        created = service(connection).subscribe(g.principal.account_id, target_type, target_id)
    return jsonify(created), 201


@blueprint.patch("/api/v1/subscriptions/<subscription_id>")
@require_auth("passenger")
def update_subscription(subscription_id: str) -> Any:
    subscription_uuid = parse_uuid("subscription_id", subscription_id)
    active = json_object({"active"})["active"]
    if not isinstance(active, bool):
        raise RequestInvalid("active must be true or false.")
    with connect(database_url(), "notification") as connection:
        updated = service(connection).set_active(g.principal.account_id, subscription_uuid, active)
    return jsonify(updated)


@blueprint.delete("/api/v1/subscriptions/<subscription_id>")
@require_auth("passenger")
def delete_subscription(subscription_id: str) -> Any:
    subscription_uuid = parse_uuid("subscription_id", subscription_id)
    with connect(database_url(), "notification") as connection:
        service(connection).remove(g.principal.account_id, subscription_uuid)
    return "", 204


@blueprint.get("/api/v1/notification-preferences")
@require_auth("passenger")
def get_preferences() -> Any:
    with connect(database_url(), "notification") as connection:
        stored = service(connection).get_preferences(g.principal.account_id)
    return jsonify(stored)


@blueprint.put("/api/v1/notification-preferences")
@require_auth("passenger")
def replace_preferences() -> Any:
    event_types = parse_event_types(json_object({"event_types"})["event_types"])
    with connect(database_url(), "notification") as connection:
        stored = service(connection).replace_preferences(g.principal.account_id, event_types)
    return jsonify(stored)


@blueprint.get("/api/v1/notification-preferences/time-windows")
@require_auth("passenger")
def get_time_windows() -> Any:
    with connect(database_url(), "notification") as connection:
        stored = service(connection).get_time_windows(g.principal.account_id)
    return jsonify(stored)


@blueprint.put("/api/v1/notification-preferences/time-windows")
@require_auth("passenger")
def replace_time_windows() -> Any:
    try:
        windows = parse_windows(json_object({"time_windows"})["time_windows"])
    except WindowInvalid as error:
        raise RequestInvalid(str(error)) from None
    with connect(database_url(), "notification") as connection:
        stored = service(connection).replace_time_windows(g.principal.account_id, windows)
    return jsonify(stored)


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(SubscriptionNotFound)
def subscription_not_found(error: SubscriptionNotFound) -> Any:
    return error_response("SUBSCRIPTION_NOT_FOUND", "No subscription with this id exists.", 404)


@blueprint.errorhandler(SubscriptionAlreadyExists)
def subscription_already_exists(error: SubscriptionAlreadyExists) -> Any:
    return error_response(
        "SUBSCRIPTION_ALREADY_EXISTS", "You are already subscribed to this target.", 409
    )


@blueprint.errorhandler(SubscriptionLimitReached)
def subscription_limit_reached(error: SubscriptionLimitReached) -> Any:
    return error_response(
        "SUBSCRIPTION_LIMIT_REACHED",
        f"You can have at most {SUBSCRIPTION_LIMIT} subscriptions.",
        422,
    )
