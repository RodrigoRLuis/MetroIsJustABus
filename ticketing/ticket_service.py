from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from ticketing.ticket_lifecycle import TicketLifecycle
from ticketing.ticket_repository import TicketRepository


def effective_ticket(row, instant: datetime):
    lifecycle = TicketLifecycle(
        row["state"], row["remaining_journeys"], row["valid_from"], row["valid_until"]
    )
    return {**row, "state": lifecycle.state_at(instant)}


class TicketService:
    def __init__(self, repository: TicketRepository, clock: Callable[[], datetime]):
        self.repository = repository
        self.clock = clock

    def list(self, account_id: UUID):
        instant = self.clock()
        return [effective_ticket(row, instant) for row in self.repository.list_owned(account_id)]

    def get(self, account_id: UUID, ticket_id: UUID):
        instant = self.clock()
        row = self.repository.find_owned(account_id, ticket_id)
        if row is None:
            return None
        return effective_ticket(row, instant)
