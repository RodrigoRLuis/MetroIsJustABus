"""Ticket type input and catalogue rules."""

import re
from decimal import Decimal
from uuid import UUID


class InvalidInput(ValueError):
    pass


class UnknownType(Exception):
    pass


class KeyConflict(Exception):
    pass


def bounded_integer(value, minimum):
    # OpenAPI treats a JSON number with zero fractional part as an integer.
    if (
        isinstance(value, Decimal)
        and value.is_finite()
        and minimum <= value <= 2147483647
        and value == value.to_integral_value()
    ):
        value = int(value)
    if type(value) is not int or not minimum <= value <= 2147483647:
        raise InvalidInput("Invalid integer amount, validity or journey allowance.")
    return value


def validate_terms(data):
    fields = {"name", "price", "validity_minutes", "permitted_journeys", "conditions", "active"}
    if not isinstance(data, dict) or data.keys() != fields:
        raise InvalidInput("A complete ticket type is required.")
    for field in ("name", "conditions"):
        value = data[field]
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise InvalidInput(f"Invalid {field}.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise InvalidInput(f"Invalid {field}.") from error
    price = data["price"]
    if not isinstance(price, dict) or price.keys() != {"amount", "currency"}:
        raise InvalidInput("Specify amount and currency.")
    if not isinstance(price["currency"], str) or not re.fullmatch("[A-Z]{3}", price["currency"]):
        raise InvalidInput("Invalid currency.")
    if not isinstance(data["active"], bool):
        raise InvalidInput("Invalid availability flag.")
    return {
        **data,
        "price": {**price, "amount": bounded_integer(price["amount"], 0)},
        "validity_minutes": bounded_integer(data["validity_minutes"], 1),
        "permitted_journeys": bounded_integer(data["permitted_journeys"], 1),
    }


def present(type_id: UUID, revision: int, terms: dict):
    return {"ticket_type_id": str(type_id), "revision": revision, **terms}


def commercial_terms_changed(current, replacement):
    return any(current[field] != replacement[field] for field in replacement if field != "active")


def replay(record, terms):
    if record["payload"] != terms:
        raise KeyConflict
    return record["response"]
