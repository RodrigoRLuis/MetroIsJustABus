from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError

import pytest

from core.messaging import EventPublisher, RabbitMQManagementApi
from testsupport import contracts


class ManagementResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self) -> bytes:
        return self.body


def test_nfr_rel_02_management_api_unavailable_prevents_publish():
    calls = []
    sleeps = []

    def urlopen_fn(request, timeout):
        calls.append((request.get_method(), timeout))
        if request.get_method() == "GET":
            return ManagementResponse(b'{"arguments": {}}')
        raise URLError("Management API unavailable")

    management_api = RabbitMQManagementApi(
        "http://rabbitmq:15672/api",
        "metro",
        "secret",
        urlopen_fn=urlopen_fn,
        sleep_fn=sleeps.append,
    )
    connection = MagicMock()
    publisher = EventPublisher(connection, management_api)
    event = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.scheduled-v1.schema.json"
    )["examples"][0]

    with pytest.raises(RuntimeError, match="failed after 3 attempts"):
        publisher.publish(event)

    assert [method for method, _ in calls].count("PUT") == 3
    assert all(timeout == 5 for _, timeout in calls)
    assert sleeps == [0.25, 0.5]
    publisher.channel().basic_publish.assert_not_called()


def test_nfr_rel_02_management_api_allows_missing_queue():
    def urlopen_fn(request, timeout):
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    management_api = RabbitMQManagementApi(
        "http://rabbitmq:15672/api",
        "metro",
        "secret",
        urlopen_fn=urlopen_fn,
        sleep_fn=lambda _: pytest.fail("404 must not be retried"),
    )

    assert management_api.queue_arguments("missing.queue") is None


def test_nfr_rel_02_management_api_does_not_retry_client_errors():
    calls = []
    sleeps = []

    def urlopen_fn(request, timeout):
        calls.append(request.get_method())
        raise HTTPError(request.full_url, 400, "Bad Request", None, None)

    management_api = RabbitMQManagementApi(
        "http://rabbitmq:15672/api",
        "metro",
        "secret",
        urlopen_fn=urlopen_fn,
        sleep_fn=sleeps.append,
    )

    with pytest.raises(RuntimeError, match="HTTP 400"):
        management_api.apply_dead_letter_policy("ticketing.core-events.v1", "ticketing.dead-letter")

    assert calls == ["PUT"]
    assert sleeps == []
