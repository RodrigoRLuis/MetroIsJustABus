import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--ticketing-external",
        action="store_true",
        help="Require real PostgreSQL and HTTP test dependencies; absence is a failure",
    )


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: requires real PostgreSQL")
    config.addinivalue_line(
        "markers", "acceptance: requires deployed Ticketing HTTP and PostgreSQL"
    )


@pytest.fixture
def definition_payload():
    return {
        "name": "Day ticket",
        "price": {"amount": 160, "currency": "EUR"},
        "validity_duration_seconds": 86400,
        "conditions_of_use": "One passenger",
        "permitted_journeys": 4,
        "is_active": True,
    }


@pytest.fixture
def instant():
    return datetime(2026, 11, 17, 12, tzinfo=timezone.utc)


def required_test_environment(config, name):
    value = os.getenv(name)
    if value:
        return value
    message = f"{name} is required; run python -m ticketing.tests.run --independent"
    if config.getoption("--ticketing-external"):
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture
def database_url(request):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    base_url = required_test_environment(request.config, "TICKETING_TEST_DATABASE_URL")
    name = "ticketing_test_" + uuid4().hex
    options = conninfo_to_dict(base_url)
    options["dbname"] = name
    options["connect_timeout"] = "2"
    # Each test owns a database; it never truncates application or historical rows.
    with psycopg.connect(base_url, autocommit=True, connect_timeout=2) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield make_conninfo(**options)
    finally:
        with psycopg.connect(base_url, autocommit=True, connect_timeout=2) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )


@pytest.fixture
def repository(database_url):
    from ticketing.migrate import migrate
    from ticketing.repositories.ticket_types import TicketTypeRepository

    migrate(database_url)
    return TicketTypeRepository(database_url)
