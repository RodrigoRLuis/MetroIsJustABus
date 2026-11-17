"""Business orchestration; repositories own atomic persistence operations."""

import re
from datetime import datetime, timezone
from uuid import UUID

from ticketing.domain.ticket_types import MAX_INTEGER, Definition, InvalidRequest


def parse_id(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise InvalidRequest() from None


class TicketTypeService:
    def __init__(self, repository, clock=None):
        self.repository = repository
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def create(self, payload, principal_scope, key):
        if (
            type(key) is not str
            or re.fullmatch(r"[!-~]{1,128}", key) is None
            or type(principal_scope) is not str
            or not principal_scope
        ):
            raise InvalidRequest()
        definition = Definition.from_payload(payload)
        return self.repository.create(definition, principal_scope, key, self.clock())

    def replace(self, ticket_type_id, payload):
        ticket_type_id = parse_id(ticket_type_id)
        if type(payload) is not dict or "expected_version" not in payload:
            raise InvalidRequest()
        version = payload["expected_version"]
        if type(version) is not int or not 1 <= version <= MAX_INTEGER:
            raise InvalidRequest()
        definition = Definition.from_payload(
            {k: v for k, v in payload.items() if k != "expected_version"}
        )
        return self.repository.replace(ticket_type_id, version, definition, self.clock())

    def get(self, ticket_type_id, *, public=True):
        return self.repository.get(parse_id(ticket_type_id), public=public)

    def list(self, limit=20, offset=0, *, public=True, is_active=None):
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(offset) is not int
            or offset < 0
            or (is_active is not None and type(is_active) is not bool)
            or (public and is_active is not None)
        ):
            raise InvalidRequest()
        return self.repository.list(limit, offset, public=public, is_active=is_active)
