"""Fixtures shared by every component's tests. Helpers live in `testsupport/`."""

import os
from collections.abc import Iterator

import pytest

from testsupport.database import DatabaseFactory, ensure_app_roles, require_url
from testsupport.keys import KeyPair, session_key_pair

# Set at import, before any test module imports core.app, which builds the app and loads the
# signing key at import time (TD-009). One pair per session; any key in the shell is ignored.
os.environ["JWT_PRIVATE_KEY"] = session_key_pair().private_pem
os.environ["JWT_PUBLIC_KEY"] = session_key_pair().public_pem


@pytest.fixture
def signing_keys() -> KeyPair:
    return session_key_pair()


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
