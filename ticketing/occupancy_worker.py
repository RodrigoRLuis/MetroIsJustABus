import logging
from threading import Event

import psycopg

from ticketing.backfill import DependencyUnavailable
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector

logger = logging.getLogger(__name__)


def project_occupancy(database_url: str, stopped: Event) -> None:
    projector = OccupancyProjector(OccupancyRepository(database_url))
    while not stopped.is_set():
        try:
            projector.project_batch()
        except (psycopg.Error, DependencyUnavailable) as error:
            logger.warning("Occupancy projection failed (%s)", type(error).__name__)
        stopped.wait(1)
