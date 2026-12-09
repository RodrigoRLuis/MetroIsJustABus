from unittest.mock import MagicMock

import pytest

from core.messaging import EventPublisher
from testsupport import contracts


def test_nfr_com_04_publish_uses_mandatory_and_publisher_confirms():
    connection = MagicMock()
    publisher = EventPublisher(connection)
    event = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.scheduled-v1.schema.json"
    )["examples"][0]

    publisher.publish(event)

    channel = publisher.channel()
    channel.confirm_delivery.assert_called_once_with()
    channel.basic_publish.assert_called_once()
    kwargs = channel.basic_publish.call_args.kwargs
    assert kwargs["exchange"] == EventPublisher.exchange
    assert kwargs["routing_key"] == "core.trip.scheduled"
    assert kwargs["mandatory"] is True


def test_nfr_com_06_published_message_carries_event_id_and_correlation_id():
    connection = MagicMock()
    event = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.scheduled-v1.schema.json"
    )["examples"][0]

    EventPublisher(connection).publish(event)

    properties = connection.channel.return_value.basic_publish.call_args.kwargs["properties"]
    assert properties.delivery_mode == 2
    assert properties.content_type == "application/json"
    assert properties.message_id == str(event["event_id"])
    assert properties.correlation_id == event["correlation_id"]


def test_fr_net_06_message_type_is_event_type():
    connection = MagicMock()
    event = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.cancelled-v1.schema.json"
    )["examples"][0]

    EventPublisher(connection).publish(event)

    properties = connection.channel.return_value.basic_publish.call_args.kwargs["properties"]
    assert properties.type == "core.trip.cancelled"


def test_nfr_com_04_publish_propagates_broker_failure():
    # The publisher must not swallow a broker failure, so the outbox keeps the event. The
    # unroutable case itself runs against a real broker in tests/integration/test_event_routing.py.
    connection = MagicMock()
    connection.channel.return_value.basic_publish.side_effect = RuntimeError("unroutable")
    publisher = EventPublisher(connection)
    event = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.scheduled-v1.schema.json"
    )["examples"][0]

    with pytest.raises(RuntimeError, match="unroutable"):
        publisher.publish(event)


def test_nfr_rel_02_invalid_event_not_published():
    connection = MagicMock()
    publisher = EventPublisher(connection)

    with pytest.raises(Exception):
        publisher.publish({"event_type": "core.unknown.event"})

    connection.channel.return_value.basic_publish.assert_not_called()
