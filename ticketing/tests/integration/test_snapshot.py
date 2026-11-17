from contextlib import contextmanager
from unittest.mock import patch

import pytest

from ticketing.domain.ticket_types import Definition
from ticketing.repositories.ticket_types import TicketTypeRepository

pytestmark = pytest.mark.integration


def test_fr_tkt_02_page_and_count_share_snapshot(repository, definition_payload, instant):
    definition = Definition.from_payload(definition_payload)
    repository.create(definition, "staff", "first", instant)
    original_connection = repository.connection
    other = TicketTypeRepository(repository.database_url)

    class InterleavedConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, query, params=()):
            cursor = self.connection.execute(query, params)
            if query.startswith("SELECT count(*)"):
                extra = Definition.from_payload({**definition_payload, "name": "Concurrent insert"})
                other.create(extra, "staff", "second", instant)
            return cursor

    @contextmanager
    def interleave(*, snapshot=False):
        with original_connection(snapshot=snapshot) as connection:
            yield InterleavedConnection(connection)

    with patch.object(repository, "connection", interleave):
        page = repository.list(20, 0)
    assert page["total"] == len(page["items"]) == 1
    assert other.list(20, 0)["total"] == 2
