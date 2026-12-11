"""Fixtures of the system tests, which run only against a disposable Compose stack (TD-002).

Change: verify-broker-failure-recovery TD-002, TD-004, TD-006.
"""

import os
from collections.abc import Iterator

import pytest

from infra.demo.client import ApiClient
from testsupport.system import (
    EVENT_PATH_SERVICES,
    Compose,
    Network,
    Passenger,
    Stack,
    api_client,
    follow_line,
    load_stack,
    register_passenger,
    seed_network,
    sign_in_staff,
    wait_for_healthy_stack,
)


@pytest.fixture(scope="session")
def stack() -> Stack:
    return load_stack(os.environ)


@pytest.fixture(scope="session", autouse=True)
def compose(stack: Stack) -> Iterator[Compose]:
    """Every service of the event path is healthy before the first test and after the last one, so
    a test that leaves a container down fails the run instead of the deployment's later steps."""
    compose = Compose(stack.compose)
    wait_for_healthy_stack(compose)
    yield compose
    wait_for_healthy_stack(compose)


@pytest.fixture(autouse=True)
def restore_stack(compose: Compose) -> Iterator[None]:
    """Brings back whatever a test stopped, even when it failed half-way (TD-006)."""
    yield
    compose.up(*EVENT_PATH_SERVICES)


@pytest.fixture
def client(stack: Stack) -> ApiClient:
    return api_client(stack)


@pytest.fixture
def staff(client: ApiClient, stack: Stack) -> str:
    return sign_in_staff(client, stack)


@pytest.fixture
def network(client: ApiClient, staff: str) -> Network:
    return seed_network(client, staff)


@pytest.fixture
def passenger(client: ApiClient, network: Network) -> Passenger:
    """A new passenger who follows the test's line."""
    passenger = register_passenger(client, network.run_id)
    follow_line(client, passenger, network.line_id)
    return passenger
