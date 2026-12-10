"""Notification history rules (TD-002, TD-003, TD-007, TD-008 of add-notification-history): paging,
not found and the response shape, and the read state (TD-003, TD-004, TD-008 of
add-notification-read-state). No HTTP, no SQL."""

import base64
import binascii
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from notification.api_support import UUID_PATTERN, utc

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
CURSOR_VERSION = 1
# A cursor this service issues is about 120 characters; anything much longer was not issued here.
MAX_CURSOR_LENGTH = 256
# Unpadded base64url. The decoder would silently skip other characters, so they are refused first.
CURSOR_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class NotificationNotFound(LookupError):
    """The account has no notification with this id (it may belong to another account)."""


class CursorInvalid(ValueError):
    """The cursor was not issued by notification."""


@dataclass(frozen=True)
class Position:
    """Where a page ends, in the list order: delivered_at, then id, both descending."""

    delivered_at: datetime
    notification_id: uuid.UUID


def encode_cursor(position: Position) -> str:
    payload = {
        "v": CURSOR_VERSION,
        "d": utc(position.delivered_at),
        "n": str(position.notification_id),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(value: str) -> Position:
    try:
        if len(value) > MAX_CURSOR_LENGTH or not CURSOR_PATTERN.match(value):
            raise ValueError("not an unpadded base64url cursor")
        payload = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        if not isinstance(payload, dict) or set(payload) != {"v", "d", "n"}:
            raise ValueError("unknown cursor shape")
        if type(payload["v"]) is not int or payload["v"] != CURSOR_VERSION:
            raise ValueError("unknown cursor version")
        delivered_at = datetime.fromisoformat(payload["d"])
        if delivered_at.tzinfo is None:
            raise ValueError("cursor instant without time zone")
        if not isinstance(payload["n"], str) or not UUID_PATTERN.match(payload["n"]):
            raise ValueError("cursor id is not a UUID")
        return Position(delivered_at, uuid.UUID(payload["n"]))
    except (binascii.Error, UnicodeDecodeError, ValueError, TypeError) as error:
        raise CursorInvalid("cursor was not issued by notification.") from error


class NotificationStore(Protocol):
    def list_notifications(
        self, account_id: uuid.UUID, after: Position | None, limit: int
    ) -> list[dict[str, Any]]: ...

    def find_notification(
        self, account_id: uuid.UUID, notification_id: uuid.UUID
    ) -> dict[str, Any] | None: ...

    def mark_read(
        self, account_id: uuid.UUID, notification_id: uuid.UUID
    ) -> dict[str, Any] | None: ...

    def mark_read_up_to(self, account_id: uuid.UUID, up_to: datetime) -> None: ...

    def count_unread(self, account_id: uuid.UUID) -> int: ...


def notification(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "notification_id": str(row["id"]),
        "event_type": row["event_type"],
        "change_type": row["change_type"],
        "event_version": row["event_version"],
        "occurred_at": utc(row["occurred_at"]),
        "delivered_at": utc(row["delivered_at"]),
        # Null while unread (add-notification-read-state TD-007).
        "read_at": None if row["read_at"] is None else utc(row["read_at"]),
        "snapshot": row["snapshot"],
    }


class NotificationService:
    def __init__(self, store: NotificationStore):
        self.store = store

    def list_page(
        self, account_id: uuid.UUID, after: Position | None, limit: int
    ) -> dict[str, Any]:
        # One row more than the page tells whether a next page exists, without a count.
        rows = self.store.list_notifications(account_id, after, limit + 1)
        page = rows[:limit]
        next_cursor = None
        if len(rows) > limit:
            last = page[-1]
            next_cursor = encode_cursor(Position(last["delivered_at"], last["id"]))
        return {"items": [notification(row) for row in page], "next_cursor": next_cursor}

    def get(self, account_id: uuid.UUID, notification_id: uuid.UUID) -> dict[str, Any]:
        row = self.store.find_notification(account_id, notification_id)
        if row is None:
            raise NotificationNotFound(str(notification_id))
        return notification(row)

    def mark_read(self, account_id: uuid.UUID, notification_id: uuid.UUID) -> dict[str, Any]:
        row = self.store.mark_read(account_id, notification_id)
        if row is None:
            raise NotificationNotFound(str(notification_id))
        return notification(row)

    def mark_read_up_to(self, account_id: uuid.UUID, up_to: datetime) -> dict[str, int]:
        """Marks the delivered notifications up to up_to read; answers the unread count left."""
        self.store.mark_read_up_to(account_id, up_to)
        return self.unread_count(account_id)

    def unread_count(self, account_id: uuid.UUID) -> dict[str, int]:
        return {"unread": self.store.count_unread(account_id)}
