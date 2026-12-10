from uuid import UUID

from flask import Blueprint, current_app, g, request

from platform_common.auth import require_auth
from platform_common.runtime import error_response, utc_instant
from ticketing.catalogue import InvalidInput
from ticketing.http_api import register_error_handlers
from ticketing.read_query import (
    decode_cursor,
    encode_cursor,
    identifier,
    parse_limit,
    query_digest,
    timestamp,
)
from ticketing.ticket_repository import TicketRepository
from ticketing.ticket_service import TicketService

tickets = Blueprint("tickets", __name__, url_prefix="/api/v1")
register_error_handlers(tickets)


def service():
    config = current_app.config
    return TicketService(TicketRepository(config["TICKETING_DATABASE_URL"]), config["TICKET_CLOCK"])


def ticket_response(row):
    return {
        "ticket_id": str(row["ticket_id"]),
        "ticket_type_id": str(row["ticket_type_id"]),
        "revision": row["revision"],
        "state": row["state"],
        "remaining_journeys": row["remaining_journeys"],
        "valid_from": utc_instant(row["valid_from"]),
        "valid_until": utc_instant(row["valid_until"]),
    }


def staff_ticket_response(row):
    return {
        **ticket_response(row),
        "account_id": str(row["account_id"]),
        "purchased_at": utc_instant(row["purchased_at"]),
    }


def staff_ticket_filters(args):
    if set(args) - {"account_id", "ticket_type_id", "state", "from", "until", "limit", "cursor"}:
        raise InvalidInput("Unknown staff ticket filter.")
    if any(len(values) != 1 for _, values in args.lists()):
        raise InvalidInput("Each staff ticket filter may be supplied once.")
    try:
        account_id = identifier(args["account_id"]) if "account_id" in args else None
        type_id = identifier(args["ticket_type_id"]) if "ticket_type_id" in args else None
        start = timestamp(args["from"]) if "from" in args else None
        end = timestamp(args["until"]) if "until" in args else None
    except (ValueError, OverflowError) as error:
        raise InvalidInput("Invalid staff ticket identifier or purchase timestamp.") from error
    state = args.get("state")
    if state not in (None, "issued", "expired", "exhausted"):
        raise InvalidInput("Invalid ticket state.")
    if start is not None and end is not None and start >= end:
        raise InvalidInput("The purchase period start must precede its end.")
    return {
        "account_id": account_id, "ticket_type_id": type_id,
        "state": state, "start": start, "end": end,
    }


@tickets.get("/tickets")
@require_auth("passenger")
def list_tickets():
    return [ticket_response(row) for row in service().list(g.principal.account_id)]


@tickets.get("/tickets/<ticket_id>")
@require_auth("passenger")
def get_ticket(ticket_id: str):
    try:
        identifier = UUID(ticket_id)
    except ValueError:
        return ticket_not_found()
    if str(identifier) != ticket_id.lower():
        return ticket_not_found()
    row = service().get(g.principal.account_id, identifier)
    if row is None:
        return ticket_not_found()
    return ticket_response(row)


@tickets.get("/admin/tickets")
@require_auth("staff")
def list_staff_tickets():
    filters = staff_ticket_filters(request.args)
    limit = parse_limit(request.args.get("limit"))
    digest = query_digest({**filters, "resource": "staff-tickets"}, limit)
    after = decode_cursor(request.args.get("cursor"), digest, "Invalid cursor for this query.")
    rows, next_position = service().list_staff(filters, limit=limit, after=after)
    return {
        "items": [staff_ticket_response(row) for row in rows],
        "next_cursor": encode_cursor(next_position, digest) if next_position else None,
    }


@tickets.get("/admin/tickets/<ticket_id>")
@require_auth("staff")
def get_staff_ticket(ticket_id: str):
    try:
        ticket_uuid = identifier(ticket_id)
    except ValueError as error:
        raise InvalidInput("Invalid ticket identifier.") from error
    row = service().get_staff(ticket_uuid)
    if row is None:
        return ticket_not_found()
    return staff_ticket_response(row)


def ticket_not_found():
    return error_response("NOT_FOUND", "Ticket unavailable.", 404)
