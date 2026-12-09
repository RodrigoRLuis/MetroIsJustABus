from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from ticketing.backfill import DependencyUnavailable, TripNotFound
from ticketing.tests.test_occupancy import snapshot
from ticketing.ticket_lifecycle import TicketLifecycle
from ticketing.trip_read_model import resolve_trip
from ticketing.validation_service import StopOutsideTrip, boarding_line, rejection_reason


def test_fr_val_02_boarding_eligibility():
    trip = snapshot()
    skipped = trip["stops"][0]
    alternative = uuid4()
    skipped.update(not_served=True, alternative_stop_id=str(alternative))
    assert boarding_line(trip, alternative) == (UUID(trip["line_id"]), "scheduled")
    assert boarding_line(trip, UUID(trip["stops"][1]["stop_id"]))[1] == "scheduled"
    with pytest.raises(StopOutsideTrip):
        boarding_line(trip, UUID(skipped["stop_id"]))
    with pytest.raises(StopOutsideTrip):
        boarding_line(trip, uuid4())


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
    assert rejection_reason(lifecycle, start + timedelta(minutes=minutes), status) == reason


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
    assert rejection_reason(ticket, start, "scheduled") is None
    assert rejection_reason(ticket, end, "scheduled") == "TICKET_EXPIRED"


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
