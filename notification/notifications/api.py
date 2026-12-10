"""HTTP handlers for the passenger's notification history (TD-007, TD-008, TD-009 of
add-notification-history) and its read state (TD-003, TD-005, TD-008 of
add-notification-read-state).

Every route verifies the passenger's token first, then validates every input, and only then opens
the database, so an unauthenticated or malformed request never reaches the data. The account always
comes from the token, never from the request.
"""

import re
from datetime import datetime
from typing import Any

from flask import Blueprint, g, jsonify, request

from notification.api_support import (
    RequestInvalid,
    database_url,
    json_object,
    parse_utc_instant,
    parse_uuid,
)
from notification.notifications.repository import NotificationRepository
from notification.notifications.service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    CursorInvalid,
    NotificationNotFound,
    NotificationService,
    Position,
    decode_cursor,
)
from platform_common.auth import require_auth
from platform_common.db import connect
from platform_common.runtime import error_response

# Plain decimal digits without a sign or leading zero; the range is checked separately.
LIMIT_PATTERN = re.compile(r"^[1-9][0-9]{0,2}$")

blueprint = Blueprint("notifications", __name__)


def parse_limit(value: str | None) -> int:
    if value is None:
        return DEFAULT_LIMIT
    if LIMIT_PATTERN.match(value) and int(value) <= MAX_LIMIT:
        return int(value)
    raise RequestInvalid(f"limit must be an integer from 1 to {MAX_LIMIT}.")


def parse_cursor(value: str | None) -> Position | None:
    if value is None:
        return None
    try:
        return decode_cursor(value)
    except CursorInvalid as error:
        raise RequestInvalid(str(error)) from error


def parse_up_to() -> datetime:
    return parse_utc_instant("up_to", json_object({"up_to"})["up_to"])


def service(connection: Any) -> NotificationService:
    return NotificationService(NotificationRepository(connection))


@blueprint.get("/api/v1/notifications")
@require_auth("passenger")
def list_notifications() -> Any:
    limit = parse_limit(request.args.get("limit"))
    after = parse_cursor(request.args.get("cursor"))
    with connect(database_url(), "notification") as connection:
        page = service(connection).list_page(g.principal.account_id, after, limit)
    return jsonify(page)


@blueprint.get("/api/v1/notifications/<notification_id>")
@require_auth("passenger")
def get_notification(notification_id: str) -> Any:
    notification_uuid = parse_uuid("notification_id", notification_id)
    with connect(database_url(), "notification") as connection:
        found = service(connection).get(g.principal.account_id, notification_uuid)
    return jsonify(found)


# The static paths read and unread-count rank above <notification_id> in Flask's router, as concrete
# paths do in OpenAPI, so neither is ever parsed as a notification id (TD-003).
@blueprint.post("/api/v1/notifications/read")
@require_auth("passenger")
def mark_notifications_read() -> Any:
    up_to = parse_up_to()
    with connect(database_url(), "notification") as connection:
        count = service(connection).mark_read_up_to(g.principal.account_id, up_to)
    return jsonify(count)


@blueprint.get("/api/v1/notifications/unread-count")
@require_auth("passenger")
def get_unread_notification_count() -> Any:
    with connect(database_url(), "notification") as connection:
        count = service(connection).unread_count(g.principal.account_id)
    return jsonify(count)


@blueprint.post("/api/v1/notifications/<notification_id>/read")
@require_auth("passenger")
def mark_notification_read(notification_id: str) -> Any:
    notification_uuid = parse_uuid("notification_id", notification_id)
    with connect(database_url(), "notification") as connection:
        marked = service(connection).mark_read(g.principal.account_id, notification_uuid)
    return jsonify(marked)


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(NotificationNotFound)
def notification_not_found(error: NotificationNotFound) -> Any:
    return error_response("NOTIFICATION_NOT_FOUND", "No notification with this id exists.", 404)
