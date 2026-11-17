from contextlib import contextmanager
from unittest.mock import patch

import psycopg
import pytest

from ticketing.domain.ticket_types import DatabaseUnavailable, Definition
from ticketing.repositories.ticket_types import TicketTypeRepository

pytestmark = pytest.mark.integration


def test_fr_tkt_01_database_timeout_returns_503(repository, definition_payload, instant):
    definition = Definition.from_payload(definition_payload)
    body, _ = repository.create(definition, "staff", "key", instant)
    with psycopg.connect(repository.database_url) as lock:
        lock.execute("SELECT id FROM ticket_types WHERE id=%s FOR UPDATE", (body["id"],))
        with pytest.raises(DatabaseUnavailable):
            repository.replace(body["id"], 1, definition, instant)
    assert repository.get(body["id"]) == body


def test_fr_tkt_01_unknown_commit_reconciled_by_key(repository, definition_payload, instant):
    definition = Definition.from_payload(definition_payload)

    @contextmanager
    def commit_acknowledgement_lost(connection):
        yield connection
        connection.commit()
        raise psycopg.OperationalError("Injected lost acknowledgement after actual commit")

    with patch("ticketing.repositories.ticket_types.transaction", commit_acknowledgement_lost):
        with pytest.raises(DatabaseUnavailable):
            repository.create(definition, "staff", "lost-response", instant)
    original, location = repository.create(definition, "staff", "lost-response", instant)
    assert repository.list(20, 0)["total"] == 1
    assert location.endswith(original["id"])


def test_fr_tkt_01_no_partial_write_after_database_failure(repository, definition_payload, instant):
    definition = Definition.from_payload(definition_payload)

    def fail_after_revision(connection, *args):
        TicketTypeRepository.insert_revision(connection, *args)
        raise psycopg.OperationalError("Injected connection failure before commit")

    with patch.object(repository, "insert_revision", fail_after_revision):
        with pytest.raises(DatabaseUnavailable):
            repository.create(definition, "staff", "partial", instant)
    assert repository.list(20, 0)["total"] == 0
    with repository.connection() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM ticket_type_creation_requests"
            ).fetchone()["n"]
            == 0
        )
    assert repository.create(definition, "staff", "partial", instant)[0]["version"] == 1
