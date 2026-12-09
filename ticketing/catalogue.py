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


class CatalogueService:
    def __init__(self, transaction):
        self.transaction = transaction

    def available(self):
        with self.transaction() as repo:
            return repo.available()

    def staff_types(self, active):
        with self.transaction() as repo:
            return repo.staff_types(active)

    def detail(self, type_id):
        with self.transaction() as repo:
            current = repo.latest(type_id, active_only=True)
            if current is None:
                raise UnknownType
            return current

    def create(self, staff_id, key, terms):
        with self.transaction() as repo:
            record = repo.find_request(staff_id, key)
            if record:
                return replay(record, terms)
            type_id = repo.insert_type(terms["active"])
            repo.append_revision(type_id, 1, terms)
            result = present(type_id, 1, terms)
            if repo.insert_request(staff_id, key, type_id, terms, result):
                return result
            # A concurrent creation won the same key. Discard the speculative writes.
            repo.rollback()
            return replay(repo.find_request(staff_id, key), terms)

    def replace(self, type_id, terms):
        with self.transaction() as repo:
            locked = repo.lock_type(type_id)
            if locked is None:
                raise UnknownType
            current = repo.latest(type_id)
            revision = current["revision"] if current else 0
            if current is None or commercial_terms_changed(current, terms):
                revision += 1
                repo.append_revision(type_id, revision, terms)
            if locked["active"] != terms["active"]:
                repo.set_active(type_id, terms["active"])
            return present(type_id, revision, terms)
