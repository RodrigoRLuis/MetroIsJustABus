from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ticketing.ticket_lifecycle import InvalidTicketTransition, TicketLifecycle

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


def test_fr_tkt_07_consume_journey():
    ticket = TicketLifecycle("issued", 2, START, END)
    after_one = ticket.consume(START)
    assert ticket.remaining_journeys == 2
    assert (after_one.stored_state, after_one.remaining_journeys) == ("issued", 1)
    exhausted = after_one.consume(END - timedelta(microseconds=1))
    assert (exhausted.stored_state, exhausted.remaining_journeys) == ("exhausted", 0)
    with pytest.raises(InvalidTicketTransition):
        exhausted.consume(START)


@pytest.mark.parametrize(
    ("state", "journeys", "instant"),
    [
        ("issued", 1, START - timedelta(microseconds=1)),
        ("issued", 1, END),
        ("issued", 0, START),
        ("expired", 1, START),
        ("exhausted", 1, START),
    ],
)
def test_fr_tkt_07_rejects_invalid_transitions(state, journeys, instant):
    ticket = TicketLifecycle(state, journeys, START, END)
    with pytest.raises(InvalidTicketTransition):
        ticket.consume(instant)
    assert (ticket.stored_state, ticket.remaining_journeys) == (state, journeys)


def test_fr_tkt_07_rejects_unknown_stored_state():
    with pytest.raises(ValueError, match="Invalid stored ticket state"):
        TicketLifecycle("unknown", 1, START, END)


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
