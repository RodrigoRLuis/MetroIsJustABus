from uuid import UUID

from flask import Blueprint, current_app

from platform_common.runtime import error_response, utc_instant
from ticketing.http_api import register_error_handlers, verified_subject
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


@tickets.get("/tickets")
def list_tickets():
    account_id = verified_subject("passenger")
    return [ticket_response(row) for row in service().list(account_id)]


@tickets.get("/tickets/<ticket_id>")
def get_ticket(ticket_id: str):
    account_id = verified_subject("passenger")
    try:
        identifier = UUID(ticket_id)
    except ValueError:
        return ticket_not_found()
    if str(identifier) != ticket_id.lower():
        return ticket_not_found()
    row = service().get(account_id, identifier)
    if row is None:
        return ticket_not_found()
    return ticket_response(row)


def ticket_not_found():
    return error_response("NOT_FOUND", "Ticket unavailable.", 404)
