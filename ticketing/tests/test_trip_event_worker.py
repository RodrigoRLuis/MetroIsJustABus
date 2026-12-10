from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest
from pika.exceptions import ProbableAuthenticationError

from platform_common.db import DependencyUnavailable
from platform_common.events import EventSchemaUnavailableError
from testsupport.core_events import body, core_event
from ticketing import trip_event_worker
from ticketing.consumer import EventConsumer
from ticketing.trip_event_worker import BACKOFF, QUEUE, consume_session, handle_delivery


def test_nfr_com_02_trip_worker_uses_assigned_queue():
    event = core_event("core.trip.updated")
    connection = Mock()
    channel = connection.channel.return_value
    process = Mock()
    sequence = Mock()
    sequence.attach_mock(process, "process")
    sequence.attach_mock(channel.basic_ack, "ack")
    channel.consume.return_value = iter([
        (SimpleNamespace(delivery_tag=1), None, b"not-json"),
        (SimpleNamespace(delivery_tag=2), None, body(event)),
        (None, None, None),
    ])

    consume_session(connection, EventConsumer(process), Event(), stop_when_idle=True)

    channel.queue_declare.assert_called_once_with(queue=QUEUE, passive=True)
    channel.consume.assert_called_once_with(QUEUE, inactivity_timeout=1)
    channel.basic_qos.assert_called_once_with(prefetch_count=1)
    channel.basic_reject.assert_called_once_with(delivery_tag=1, requeue=False)
    assert sequence.mock_calls == [call.process(event), call.ack(delivery_tag=2)]
    channel.cancel.assert_called_once()


def test_nfr_com_05_trip_worker_retries_uncommitted_delivery():
    connection, channel = Mock(), Mock()
    process = Mock(side_effect=DependencyUnavailable())
    event = core_event("core.trip.updated")

    with pytest.raises(DependencyUnavailable):
        handle_delivery(connection, channel, 1, body(event), EventConsumer(process))

    assert process.call_count == len(BACKOFF) + 1
    assert connection.sleep.call_args_list == [call(delay) for delay in BACKOFF]
    channel.basic_nack.assert_called_once_with(delivery_tag=1, requeue=True)
    channel.basic_ack.assert_not_called()
    channel.basic_reject.assert_not_called()

    process.reset_mock(side_effect=True)
    process.side_effect = [DependencyUnavailable(), None]
    handle_delivery(connection, channel, 2, body(event), EventConsumer(process))

    assert process.call_count == 2
    channel.basic_ack.assert_called_once_with(delivery_tag=2)


def test_nfr_com_05_trip_worker_leaves_event_unacked_when_schema_unavailable():
    connection, channel = Mock(), Mock()
    consumer = Mock()
    consumer.handle.side_effect = EventSchemaUnavailableError()

    with pytest.raises(EventSchemaUnavailableError):
        handle_delivery(connection, channel, 1, body(core_event("core.trip.updated")), consumer)

    channel.basic_ack.assert_not_called()
    channel.basic_nack.assert_not_called()
    channel.basic_reject.assert_not_called()


def test_nfr_com_05_trip_worker_reconnects_after_unexpected_failure(monkeypatch, caplog):
    stop = Event()
    wait = Mock(side_effect=[False])
    monkeypatch.setattr(stop, "wait", wait)
    connect = MagicMock()
    monkeypatch.setattr(trip_event_worker.pika, "BlockingConnection", connect)
    session = Mock(side_effect=[RuntimeError("private error details"), None])

    def consume_until_stopped(*args):
        session(*args)
        stop.set()

    monkeypatch.setattr(trip_event_worker, "consume_session", consume_until_stopped)
    trip_event_worker.consume_trip_events("unused", "amqp://guest:guest@localhost/", stop)

    assert connect.call_count == 2
    wait.assert_called_once_with(BACKOFF[-1])
    assert "Unexpected trip event consumer failure (RuntimeError)" in caplog.text
    assert "private error details" not in caplog.text


def test_nfr_sec_05_trip_consumer_retries_on_broker_auth_refusal(monkeypatch, caplog):
    """secure-broker-access: ticketing does not wait for the broker's users to be provisioned, so a
    refused login is retried with backoff, logged without the URL, until the login is accepted."""
    stop = Event()
    waits: list[float] = []
    monkeypatch.setattr(stop, "wait", lambda seconds: waits.append(seconds) or False)
    refusal = ProbableAuthenticationError("amqp://ticketing:secret-password@rabbitmq:5672/")
    connect = MagicMock(side_effect=[refusal, refusal, MagicMock()])
    monkeypatch.setattr(trip_event_worker.pika, "BlockingConnection", connect)
    sessions = []

    def consume_until_stopped(*args):
        sessions.append(args)
        stop.set()

    monkeypatch.setattr(trip_event_worker, "consume_session", consume_until_stopped)
    url = "amqp://ticketing:secret-password@rabbitmq:5672/"
    trip_event_worker.consume_trip_events("unused", url, stop)

    assert connect.call_count == 3
    assert len(sessions) == 1
    assert waits == list(BACKOFF[:2])
    assert "secret-password" not in caplog.text and "amqp://" not in caplog.text
