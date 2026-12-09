"""HTTP handler for GET /api/v1/admin/audit-entries, staff only (FR-HIS-02, NFR-SEC-01): check the
staff token, validate the filters, call the read service, map the page. The body follows
contracts/openapi/core-v1.yaml."""

from typing import Any

from flask import Blueprint, jsonify, request

from core.audit.model import ENTITY_TYPES, AuditFilter, Position
from core.audit.repository import AuditRepository
from core.audit.service import AuditReader
from core.database import connect
from core.trips.api import (
    RequestInvalid,
    database_url,
    decode_keyset,
    encode_keyset,
    optional,
    parse_instant,
    parse_limit,
    parse_uuid,
)
from platform_common.auth import require_auth
from platform_common.runtime import error_response

AUDIT_ENTRIES = "/api/v1/admin/audit-entries"

blueprint = Blueprint("audit", __name__)


def entity_type(name: str, value: str) -> str:
    if value not in ENTITY_TYPES:
        raise RequestInvalid(f"{name} must be one of {', '.join(ENTITY_TYPES)}.")
    return value


def audit_filter() -> AuditFilter:
    filters = AuditFilter(
        occurred_from=optional("from", parse_instant),
        occurred_until=optional("until", parse_instant),
        entity_type=optional("entity_type", entity_type),
        entity_id=optional("entity_id", parse_uuid),
        actor_account_id=optional("actor_account_id", parse_uuid),
    )
    start, end = filters.occurred_from, filters.occurred_until
    # An empty [t, t) selects nothing, so it is a malformed request, as in the disruption list.
    if start is not None and end is not None and start >= end:
        raise RequestInvalid("from must be before until.")
    return filters


@blueprint.get(AUDIT_ENTRIES)
@require_auth(role="staff")
def list_audit_entries() -> Any:
    filters = audit_filter()
    cursor = request.args.get("cursor")
    after = Position(*decode_keyset(cursor)) if cursor is not None else None
    limit = parse_limit(request.args.get("limit"))
    with connect(database_url()) as connection:
        items, position = AuditReader(AuditRepository(connection)).list_entries(
            filters, after, limit
        )
    next_cursor = (
        encode_keyset(position.occurred_at, position.audit_entry_id) if position else None
    )
    return jsonify({"items": items, "next_cursor": next_cursor})


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)
