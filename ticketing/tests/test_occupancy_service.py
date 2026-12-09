from unittest.mock import Mock
from uuid import uuid4

import pytest

from testsupport import contracts
from ticketing.backfill import CoreBackfillClient, DependencyUnavailable
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyService

TRIP = contracts.load(contracts.CONTRACTS / "schemas/trip-v1.schema.json")["examples"][0]


@pytest.mark.parametrize(
    "reply",
    [None, {}, {"capacity": 4}, *({**TRIP, "capacity": value} for value in (None, 0, True, "4"))],
)
def test_nfr_com_05_occupancy_rejects_malformed_backfill(reply):
    repository = Mock(spec=OccupancyRepository)
    repository.trip.return_value = None
    backfill = Mock(spec=CoreBackfillClient)
    backfill.get_trip.return_value = reply
    trip_id = uuid4()

    with pytest.raises(DependencyUnavailable, match="invalid trip snapshot"):
        OccupancyService(repository, backfill).current(trip_id, "correlation")

    backfill.get_trip.assert_called_once_with(str(trip_id), "correlation")
    repository.retain_trip.assert_not_called()
    repository.projected_boardings.assert_not_called()
