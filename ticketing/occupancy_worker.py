import logging
from threading import Event

from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector

logger = logging.getLogger(__name__)


def project_occupancy(database_url: str, stopped: Event) -> None:
    projector = OccupancyProjector(OccupancyRepository(database_url))
    while not stopped.is_set():
        try:
            projector.project_batch()
        except Exception as error:
            logger.warning("Occupancy projection scan failed (%s)", type(error).__name__)
        stopped.wait(1)
