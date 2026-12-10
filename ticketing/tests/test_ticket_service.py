from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

from ticketing.ticket_repository import TicketRepository
from ticketing.ticket_service import TicketService

NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def ticket(valid_until, remaining_journeys):
    return {
        "ticket_id": uuid4(),
        "ticket_type_id": uuid4(),
        "revision": 1,
        "state": "issued",
        "remaining_journeys": remaining_journeys,
        "valid_from": NOW - timedelta(hours=1),
        "valid_until": valid_until,
    }


def test_fr_tkt_06_ticket_service_lists_effective_states():
    repository = Mock(spec=TicketRepository)
    clock = Mock(return_value=NOW)
    active = ticket(NOW + timedelta(hours=1), 1)
    expired = ticket(NOW, 1)
    exhausted = ticket(NOW, 0)
    repository.list_owned.return_value = [active, expired, exhausted]
    account_id = uuid4()

    assert TicketService(repository, clock).list(account_id) == [
        active,
        {**expired, "state": "expired"},
        {**exhausted, "state": "exhausted"},
    ]
    assert expired["state"] == exhausted["state"] == "issued"
    repository.list_owned.assert_called_once_with(account_id)
    clock.assert_called_once_with()


def test_fr_tkt_06_ticket_service_gets_owned_ticket_or_none():
    repository = Mock(spec=TicketRepository)
    row = ticket(NOW, 1)
    repository.find_owned.side_effect = [row, None]
    service = TicketService(repository, lambda: NOW)
    account_id, missing_id = uuid4(), uuid4()

    assert service.get(account_id, row["ticket_id"]) == {**row, "state": "expired"}
    repository.find_owned.assert_called_once_with(account_id, row["ticket_id"])
    assert service.get(account_id, missing_id) is None
    repository.find_owned.assert_called_with(account_id, missing_id)


@pytest.mark.parametrize("row_count", [0, 2, 3])
def test_fr_tkt_10_staff_ticket_page_fetches_one_extra_row(row_count):
    repository = Mock(spec=TicketRepository)
    clock = Mock(return_value=NOW)
    limit = 2
    rows = [{"ticket_id": uuid4(), "purchased_at": NOW} for _ in range(row_count)]
    repository.list_staff.return_value = rows
    filters = {"state": "issued"}
    after = (NOW, uuid4())

    page, next_position = TicketService(repository, clock).list_staff(
        filters, limit=limit, after=after,
    )

    assert page == rows[:limit]
    expected = (NOW, rows[limit - 1]["ticket_id"]) if row_count > limit else None
    assert next_position == expected
    repository.list_staff.assert_called_once_with(filters, at=NOW, limit=limit + 1, after=after)
    clock.assert_called_once_with()
