"""Fixtures shared by every component's tests. Helpers live in `testsupport/`."""

from collections.abc import Iterator

import pytest

from testsupport.database import DatabaseFactory, ensure_app_roles, require_url


@pytest.fixture
def database_factory() -> Iterator[DatabaseFactory]:
    """Create fresh databases (migrated by default) for one test and drop them afterwards."""
    admin_url = require_url("TEST_POSTGRES_URL")
    ensure_app_roles(admin_url)
    factory = DatabaseFactory(admin_url)
    try:
        yield factory
    finally:
        factory.drop_all()


@pytest.fixture
def rabbitmq_url() -> str:
    return require_url("TEST_RABBITMQ_URL")
