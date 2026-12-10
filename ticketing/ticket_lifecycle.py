from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

TicketState = Literal["issued", "expired", "exhausted"]


class InvalidTicketTransition(ValueError):
    """A ticket cannot consume a journey at the requested instant."""


@dataclass(frozen=True)
class TicketLifecycle:
    stored_state: str
    remaining_journeys: int
    valid_from: datetime
    valid_until: datetime

    def __post_init__(self):
        if self.stored_state not in ("issued", "expired", "exhausted"):
            raise ValueError("Invalid stored ticket state")

    def state_at(self, instant: datetime) -> TicketState:
        # Keep the pre-pagination state filter in ticket_repository.STAFF_TICKETS in sync.
        if self.stored_state == "exhausted" or self.remaining_journeys == 0:
            return "exhausted"
        if self.stored_state == "expired" or instant >= self.valid_until:
            return "expired"
        return "issued"

    def usable_at(self, instant: datetime) -> bool:
        return self.state_at(instant) == "issued" and self.valid_from <= instant

    def consume(self, instant: datetime) -> "TicketLifecycle":
        if not self.usable_at(instant):
            raise InvalidTicketTransition("Ticket is not usable at this instant")
        remaining = self.remaining_journeys - 1
        return replace(
            self,
            remaining_journeys=remaining,
            stored_state="issued" if remaining else "exhausted",
        )
