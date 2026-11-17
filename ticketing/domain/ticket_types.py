"""Ticketing-owned values and errors, independent of HTTP and persistence."""

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

MAX_INTEGER = 2147483647


class TicketTypeError(Exception):
    code = "INVALID_TICKET_TYPE"
    message = "Invalid ticket type terms"


class InvalidRequest(TicketTypeError):
    code = "INVALID_REQUEST"
    message = "Invalid request"


class NotFound(TicketTypeError):
    code = "TICKET_TYPE_NOT_FOUND"
    message = "Ticket type not found"


class NameConflict(TicketTypeError):
    code = "TICKET_TYPE_NAME_CONFLICT"
    message = "Ticket type name is already in use"


class VersionConflict(TicketTypeError):
    code = "TICKET_TYPE_VERSION_CONFLICT"
    message = "Ticket type has changed; read its current version before replacing it"


class KeyConflict(TicketTypeError):
    code = "IDEMPOTENCY_KEY_CONFLICT"
    message = "Idempotency key was used with different input"


class DatabaseUnavailable(TicketTypeError):
    code = "TICKETING_DATABASE_UNAVAILABLE"
    message = "Ticketing database is temporarily unavailable"


@dataclass(frozen=True)
class Definition:
    name: str
    amount: int
    currency: str
    validity_duration_seconds: int
    conditions_of_use: str
    permitted_journeys: int
    is_active: bool

    @classmethod
    def from_payload(cls, payload):
        fields = {
            "name",
            "price",
            "validity_duration_seconds",
            "conditions_of_use",
            "permitted_journeys",
            "is_active",
        }
        if type(payload) is not dict or set(payload) != fields:
            raise InvalidRequest()
        price = payload["price"]
        if type(price) is not dict or set(price) != {"amount", "currency"}:
            raise InvalidRequest()
        strings = [payload["name"], payload["conditions_of_use"], price["currency"]]
        integers = [
            price["amount"],
            payload["validity_duration_seconds"],
            payload["permitted_journeys"],
        ]
        if (
            any(type(v) is not str for v in strings)
            or any(type(v) is not int for v in integers)
            or type(payload["is_active"]) is not bool
        ):
            raise InvalidRequest()
        name, conditions, currency = strings[0].strip(), strings[1].strip(), strings[2]
        if (
            not 1 <= len(name) <= 120
            or not 1 <= len(conditions) <= 4000
            or "\x00" in name
            or "\x00" in conditions
            or re.fullmatch(r"[A-Z]{3}", currency, flags=re.ASCII) is None
            or not 0 <= integers[0] <= MAX_INTEGER
            or any(not 1 <= v <= MAX_INTEGER for v in integers[1:])
        ):
            raise TicketTypeError()
        return cls(
            name, integers[0], currency, integers[1], conditions, integers[2], payload["is_active"]
        )

    def payload(self):
        values = asdict(self)
        values["price"] = {"amount": values.pop("amount"), "currency": values.pop("currency")}
        return values


def utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Clock must return an aware instant")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
