from datetime import datetime
from uuid import UUID

import psycopg
from flask import Blueprint, current_app

from platform_common.runtime import error_response, utc_instant
from ticketing.http_api import register_error_handlers, unavailable, verified_subject
from ticketing.ticket_lifecycle import TicketLifecycle
from ticketing.ticket_repository import find_owned_ticket, list_owned_tickets

tickets = Blueprint("tickets", __name__, url_prefix="/api/v1")
register_error_handlers(tickets)
tickets.register_error_handler(psycopg.errors.QueryCanceled, unavailable)


def ticket_response(row, instant: datetime):
    lifecycle = TicketLifecycle(
        row["state"], row["remaining_journeys"], row["valid_from"], row["valid_until"]
    )
    return {
        "ticket_id": str(row["ticket_id"]),
        "ticket_type_id": str(row["ticket_type_id"]),
        "revision": row["revision"],
        "state": lifecycle.state_at(instant),
        "remaining_journeys": lifecycle.remaining_journeys,
        "valid_from": utc_instant(lifecycle.valid_from),
        "valid_until": utc_instant(lifecycle.valid_until),
    }


@tickets.get("/tickets")
def list_tickets():
    account_id = verified_subject("passenger")
    config = current_app.config
    instant = config["TICKET_CLOCK"]()
    rows = list_owned_tickets(config["TICKETING_DATABASE_URL"], account_id)
    return [ticket_response(row, instant) for row in rows]


@tickets.get("/tickets/<ticket_id>")
def get_ticket(ticket_id: str):
    account_id = verified_subject("passenger")
    config = current_app.config
    try:
        identifier = UUID(ticket_id)
    except ValueError:
        return ticket_not_found()
    if str(identifier) != ticket_id.lower():
        return ticket_not_found()
    instant = config["TICKET_CLOCK"]()
    row = find_owned_ticket(config["TICKETING_DATABASE_URL"], account_id, identifier)
    if row is None:
        return ticket_not_found()
    return ticket_response(row, instant)


def ticket_not_found():
    return error_response("NOT_FOUND", "Ticket unavailable.", 404)
