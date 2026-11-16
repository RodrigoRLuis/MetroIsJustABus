"""HTTP handlers: authenticate, validate input, call a service, map the response."""

from datetime import datetime, timezone
from typing import Any, Callable

from flask import Blueprint, g, jsonify, request

from notification.auth import Unauthenticated, authenticate
from notification.domain import CATEGORIES, CHANNELS, TARGET_TYPES, Conflict, is_uuid
from notification.repository import DependencyUnavailable
from notification.services import (
    NotFound,
    NotificationHistory,
    PreferenceService,
    SubscriptionService,
)
from platform_common.runtime import error_response, required_env

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


class ValidationError(Exception):
    pass


def _instant(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _subscription(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "subscription_id": row["subscription_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "active": row["active"],
        "created_at": _instant(row["created_at"]),
        "updated_at": _instant(row["updated_at"]),
    }


def _notification(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "notification_id": row["notification_id"],
        "event_id": row["event_id"],
        "event_type": row["event_type"],
        "category": row["category"],
        "data": row["data"],
        "channel": row["channel"],
        "status": row["status"],
        "attempts": row["attempts"],
        "occurred_at": _instant(row["occurred_at"]),
        "created_at": _instant(row["created_at"]),
        "delivered_at": _instant(row["delivered_at"]),
    }


def _json_object() -> dict[str, Any]:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError("The request body must be a JSON object.")
    return body


def _only(body: dict[str, Any], allowed: set[str]) -> None:
    unknown = set(body) - allowed
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}.")


def _target(body: dict[str, Any]) -> tuple[str, str]:
    if body.get("target_type") not in TARGET_TYPES:
        raise ValidationError("target_type must be line, stop or trip.")
    if not is_uuid(body.get("target_id")):
        raise ValidationError("target_id must be a UUID.")
    return body["target_type"], body["target_id"]


def _uuid_or_not_found(value: str) -> str:
    # An id that is not a UUID cannot name anything: same answer as an unknown one.
    if not is_uuid(value):
        raise NotFound()
    return value.lower()


def _integer(name: str, default: int, minimum: int, maximum: int | None) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdigit():
        raise ValidationError(f"{name} must be a whole number.")
    value = int(raw)
    if value < minimum or (maximum is not None and value > maximum):
        raise ValidationError(f"{name} is out of range.")
    return value


def create_api(repository_factory: Callable[[], Any], clock: Callable[[], datetime]) -> Blueprint:
    api = Blueprint("notification_api", __name__, url_prefix="/api/v1")

    @api.before_request
    def require_passenger() -> Any:
        # Every service verifies the token and the role itself, before any business logic.
        try:
            identity = authenticate(
                request.headers.get("Authorization"), required_env("JWT_SECRET")
            )
        except Unauthenticated:
            return error_response("UNAUTHENTICATED", "A valid bearer token is required.", 401)
        if identity.role != "passenger":
            return error_response("FORBIDDEN", "This operation is for passengers.", 403)
        g.account_id = identity.account_id
        return None

    @api.errorhandler(ValidationError)
    def validation_error(error: ValidationError) -> Any:
        return error_response("VALIDATION_ERROR", str(error), 400)

    @api.errorhandler(DependencyUnavailable)
    def dependency_unavailable(error: DependencyUnavailable) -> Any:
        return error_response(
            "DEPENDENCY_UNAVAILABLE", "The notification database is unavailable.", 503
        )

    # Subscriptions

    @api.post("/subscriptions")
    def create_subscription() -> Any:
        body = _json_object()
        _only(body, {"target_type", "target_id"})
        target_type, target_id = _target(body)
        with repository_factory() as repository:
            try:
                created = SubscriptionService(repository, clock).create(
                    g.account_id, target_type, target_id
                )
            except Conflict:
                return _subscription_exists()
        return jsonify(_subscription(created)), 201

    @api.get("/subscriptions")
    def list_subscriptions() -> Any:
        with repository_factory() as repository:
            rows = SubscriptionService(repository, clock).list(g.account_id)
        return jsonify({"subscriptions": [_subscription(row) for row in rows]})

    @api.patch("/subscriptions/<subscription_id>")
    def update_subscription(subscription_id: str) -> Any:
        body = _json_object()
        _only(body, {"target_type", "target_id", "active"})
        changes: dict[str, Any] = {}
        if "target_type" in body or "target_id" in body:
            changes["target_type"], changes["target_id"] = _target(body)
        if "active" in body:
            if not isinstance(body["active"], bool):
                raise ValidationError("active must be true or false.")
            changes["active"] = body["active"]
        if not changes:
            raise ValidationError("Send a target, the active flag, or both.")
        try:
            with repository_factory() as repository:
                updated = SubscriptionService(repository, clock).update(
                    g.account_id, _uuid_or_not_found(subscription_id), changes
                )
        except NotFound:
            return _subscription_not_found()
        except Conflict:
            return _subscription_exists()
        return jsonify(_subscription(updated))

    @api.delete("/subscriptions/<subscription_id>")
    def delete_subscription(subscription_id: str) -> Any:
        try:
            with repository_factory() as repository:
                SubscriptionService(repository, clock).delete(
                    g.account_id, _uuid_or_not_found(subscription_id)
                )
        except NotFound:
            return _subscription_not_found()
        return "", 204

    def _subscription_exists() -> Any:
        return error_response(
            "SUBSCRIPTION_EXISTS", "You are already subscribed to that target.", 409
        )

    def _subscription_not_found() -> Any:
        return error_response("SUBSCRIPTION_NOT_FOUND", "Subscription not found.", 404)

    # Preferences

    @api.get("/notification-preferences")
    def get_preferences() -> Any:
        with repository_factory() as repository:
            return jsonify(PreferenceService(repository, clock).get(g.account_id))

    @api.put("/notification-preferences")
    def put_preferences() -> Any:
        body = _json_object()
        _only(body, {"channels", "event_categories"})
        channels = body.get("channels")
        if (
            not isinstance(channels, dict)
            or set(channels) != set(CHANNELS)
            or not all(isinstance(enabled, bool) for enabled in channels.values())
        ):
            raise ValidationError(f"channels must set exactly: {', '.join(CHANNELS)}.")
        categories = body.get("event_categories")
        if (
            not isinstance(categories, list)
            or not all(isinstance(item, str) and item in CATEGORIES for item in categories)
            or len(set(categories)) != len(categories)
        ):
            raise ValidationError(
                f"event_categories must be a list without repeats of: {', '.join(CATEGORIES)}."
            )
        with repository_factory() as repository:
            stored = PreferenceService(repository, clock).replace(
                g.account_id, channels, categories
            )
        return jsonify(stored)

    # Notification history

    @api.get("/notifications")
    def list_notifications() -> Any:
        limit = _integer("limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
        offset = _integer("offset", 0, 0, None)
        with repository_factory() as repository:
            rows = NotificationHistory(repository).list(g.account_id, limit, offset)
        return jsonify(
            {
                "notifications": [_notification(row) for row in rows],
                "limit": limit,
                "offset": offset,
            }
        )

    @api.get("/notifications/<notification_id>")
    def get_notification(notification_id: str) -> Any:
        try:
            with repository_factory() as repository:
                found = NotificationHistory(repository).get(
                    g.account_id, _uuid_or_not_found(notification_id)
                )
        except NotFound:
            return error_response("NOTIFICATION_NOT_FOUND", "Notification not found.", 404)
        return jsonify(_notification(found))

    return api
