from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from ticketing.backfill import DependencyUnavailable, TripNotFound
from ticketing.tests.test_occupancy import snapshot
from ticketing.ticket_lifecycle import TicketLifecycle
from ticketing.trip_read_model import resolve_trip
from ticketing.validation_service import (
    BoardingTrip,
    StopOutsideTrip,
    boarding_trip,
    rejection_reason,
)


def test_fr_val_02_boarding_eligibility():
    trip = snapshot()
    skipped = trip["stops"][0]
    alternative = uuid4()
    skipped.update(not_served=True, alternative_stop_id=str(alternative))
    boarding = boarding_trip(trip, alternative)
    assert boarding.line_id == UUID(trip["line_id"])
    assert boarding.status == "scheduled"
    assert boarding.starts_at == datetime.fromisoformat(skipped["expected_at"])
    with pytest.raises(StopOutsideTrip):
        boarding_trip(trip, UUID(skipped["stop_id"]))
    with pytest.raises(StopOutsideTrip):
        boarding_trip(trip, uuid4())


def test_fr_val_02_terminal_stop_is_arrival_only():
    trip = snapshot()
    first, terminal = trip["stops"]
    first_id, terminal_id = UUID(first["stop_id"]), UUID(terminal["stop_id"])
    assert boarding_trip(trip, first_id).ends_at == datetime.fromisoformat(terminal["expected_at"])
    with pytest.raises(StopOutsideTrip):
        boarding_trip(trip, terminal_id)

    replacement = uuid4()
    terminal.update(not_served=True, alternative_stop_id=str(replacement))
    with pytest.raises(StopOutsideTrip):
        boarding_trip(trip, replacement)
    assert boarding_trip(trip, first_id).ends_at == datetime.fromisoformat(terminal["expected_at"])

    terminal["alternative_stop_id"] = first["stop_id"]
    assert boarding_trip(trip, first_id).status == "scheduled"
    terminal["alternative_stop_id"] = None
    with pytest.raises(StopOutsideTrip):
        boarding_trip(trip, first_id)


@pytest.mark.parametrize(
    ("state", "journeys", "minutes", "status", "reason"),
    [
        ("issued", 1, 0, "scheduled", None),
        ("issued", 1, -1, "scheduled", "TICKET_NOT_YET_VALID"),
        ("issued", 1, 60, "scheduled", "TICKET_EXPIRED"),
        ("exhausted", 0, 60, "scheduled", "TICKET_EXHAUSTED"),
        ("issued", 1, 0, "cancelled", "TRIP_CANCELLED"),
        ("issued", 1, 0, "withdrawn", "TRIP_WITHDRAWN"),
    ],
)
def test_fr_val_03_validation_rejection_reasons(state, journeys, minutes, status, reason):
    start = datetime.fromisoformat("2026-12-05T13:00:00+00:00")
    lifecycle = TicketLifecycle(state, journeys, start, start + timedelta(hours=1))
    trip = BoardingTrip(uuid4(), status, start - timedelta(hours=1), start + timedelta(hours=2))
    assert rejection_reason(lifecycle, start + timedelta(minutes=minutes), trip) == reason


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-10-25T01:30:00+01:00", "2026-10-25T01:30:00+00:00"),
        ("2026-12-08T23:30:00+00:00", "2026-12-09T00:30:00+00:00"),
    ],
)
def test_nfr_dat_03_validation_utc_boundaries(start, end):
    start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
    ticket = TicketLifecycle("issued", 1, start, end)
    trip = BoardingTrip(uuid4(), "scheduled", start, end + timedelta(hours=1))
    assert rejection_reason(ticket, start, trip) is None
    assert rejection_reason(ticket, end, trip) == "TICKET_EXPIRED"


@pytest.mark.parametrize(
    ("start", "inside", "end"),
    [
        ("2026-10-25T01:15:00+01:00", "2026-10-25T01:00:00Z", "2026-10-25T01:30:00Z"),
        ("2026-12-08T23:30:00Z", "2026-12-09T00:00:00Z", "2026-12-09T00:30:00Z"),
    ],
)
def test_fr_val_02_trip_boarding_window(start, inside, end):
    start, inside, end = map(datetime.fromisoformat, (start, inside, end))
    before = start - timedelta(microseconds=1)
    ticket = TicketLifecycle("issued", 1, before, end + timedelta(hours=2))
    trip = BoardingTrip(uuid4(), "scheduled", start, end)
    assert rejection_reason(ticket, before, trip) == "TRIP_OUTSIDE_BOARDING_WINDOW"
    assert rejection_reason(ticket, start, trip) is None
    assert rejection_reason(ticket, inside, trip) is None
    assert rejection_reason(ticket, end, trip) == "TRIP_OUTSIDE_BOARDING_WINDOW"


def test_nfr_com_05_validation_core_backfill():
    trip = snapshot()
    trip_id = UUID(trip["trip_id"])
    repository = Mock()
    backfill = Mock()
    repository.trip.return_value = None
    backfill.get_trip.side_effect = [TripNotFound(), DependencyUnavailable(), trip]
    with pytest.raises(TripNotFound):
        resolve_trip(repository, backfill, trip_id, "correlation")
    with pytest.raises(DependencyUnavailable):
        resolve_trip(repository, backfill, trip_id, "correlation")
    repository.retain_trip.assert_not_called()
    assert resolve_trip(repository, backfill, trip_id, "correlation") is (
        repository.retain_trip.return_value
    )
    repository.trip.return_value = {"payload": trip}
    assert resolve_trip(repository, None, trip_id, "correlation") == {"payload": trip}
