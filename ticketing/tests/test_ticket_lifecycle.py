from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ticketing.ticket_lifecycle import TicketLifecycle

START = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
END = START + timedelta(hours=1)


def test_fr_tkt_07_ticket_lifecycle():
    issued = TicketLifecycle("issued", 1, START, END)
    assert not issued.usable_at(START - timedelta(microseconds=1))
    assert issued.state_at(START) == "issued"
    assert issued.usable_at(START)
    assert issued.usable_at(END - timedelta(microseconds=1))
    assert issued.state_at(END) == "expired"
    assert not issued.usable_at(END)

    depleted = TicketLifecycle("issued", 0, START, END)
    assert depleted.state_at(START) == depleted.state_at(END) == "exhausted"
    assert not depleted.usable_at(START)
    for terminal in ("expired", "exhausted"):
        ticket = TicketLifecycle(terminal, 1, START, END)
        assert ticket.state_at(START) == terminal
        assert not ticket.usable_at(START)


@pytest.mark.parametrize(
    "start",
    [
        datetime(2026, 3, 29, 0, 30, tzinfo=timezone.utc),
        datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc),
        datetime(2026, 12, 8, 23, 30, tzinfo=timezone.utc),
    ],
)
def test_nfr_dat_03_ticket_validity_boundaries(start):
    end = start + timedelta(hours=1)
    lisbon = ZoneInfo("Europe/Lisbon")
    ticket = TicketLifecycle("issued", 1, start, end)
    assert ticket.usable_at(start.astimezone(lisbon))
    assert ticket.usable_at((end - timedelta(microseconds=1)).astimezone(lisbon))
    assert not ticket.usable_at(end.astimezone(lisbon))
    assert ticket.state_at(end.astimezone(lisbon)) == "expired"
