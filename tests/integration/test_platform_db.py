"""The shared connection against a real PostgreSQL (NFR-COM-05; TD-009 of
add-subscriptions-and-preferences)."""

import pytest

from platform_common import db

pytestmark = pytest.mark.integration


def test_nfr_com_05_slow_statement_raises_dependency_unavailable(database_factory):
    database = database_factory("notification")

    # The server-side sleep outlasts the statement timeout, so the query is cancelled.
    with pytest.raises(db.DependencyUnavailable) as raised:
        with db.connect(database.app_url, "notification") as connection:
            connection.execute("SELECT pg_sleep(2)")

    assert str(raised.value) == "The notification database did not answer in time."


def test_nfr_com_05_successful_block_commits(database_factory):
    database = database_factory("notification")

    with db.connect(database.app_url, "notification") as connection:
        connection.execute("INSERT INTO processed_events (event_id) VALUES (gen_random_uuid())")

    with db.connect(database.app_url, "notification") as connection:
        assert connection.execute("SELECT count(*) FROM processed_events").fetchone()[0] == 1
