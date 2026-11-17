import pytest

from ticketing.repositories.ticket_types import TicketTypeRepository
from ticketing.tests.conftest import required_test_environment


@pytest.fixture
def deployed(request):
    database_url = required_test_environment(request.config, "TICKETING_TEST_DATABASE_URL")
    base_url = required_test_environment(request.config, "TICKETING_TEST_BASE_URL")
    return TicketTypeRepository(database_url), base_url
