from dataclasses import dataclass
from datetime import datetime
from typing import Literal

TicketState = Literal["issued", "expired", "exhausted"]


@dataclass(frozen=True)
class TicketLifecycle:
    stored_state: str
    remaining_journeys: int
    valid_from: datetime
    valid_until: datetime

    def state_at(self, instant: datetime) -> TicketState:
        if self.stored_state == "exhausted" or self.remaining_journeys == 0:
            return "exhausted"
        if self.stored_state == "expired" or instant >= self.valid_until:
            return "expired"
        return "issued"

    def usable_at(self, instant: datetime) -> bool:
        return self.state_at(instant) == "issued" and self.valid_from <= instant
