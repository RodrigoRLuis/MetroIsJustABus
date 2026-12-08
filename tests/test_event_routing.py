"""Core's queue bindings follow the event contracts (NFR-COM-02, NFR-COM-03; TD-013)."""

from collections import defaultdict

import pytest

from core.messaging import CATCH_ALL, QUEUE_BINDINGS, EventPublisher
from testsupport import contracts


class RecordingChannel:
    is_open = True

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, kwargs))

        return record


class RecordingConnection:
    def __init__(self):
        self.channel_instance = RecordingChannel()

    def channel(self):
        return self.channel_instance


class RecordingManagementApi:
    def __init__(self):
        self.policies = []

    def queue_arguments(self, queue):
        return None

    def apply_dead_letter_policy(self, queue, exchange):
        self.policies.append((queue, exchange))


def contract_bindings() -> dict[str, set[str]]:
    bindings: dict[str, set[str]] = defaultdict(set)
    for path in (contracts.CONTRACTS / "events").glob("core.*-v1.schema.json"):
        document = contracts.load(path)
        event_type = document["properties"]["event_type"]["const"]
        assert len(document["x-queues"]) == len(document["x-consumers"]), path.name
        for consumer, queue in zip(document["x-consumers"], document["x-queues"]):
            assert queue == f"{consumer}.core-events.v1", path.name
            bindings[queue].add(event_type)
    return dict(bindings)


def test_nfr_com_02_core_routes_events_to_assigned_queues():
    expected = contract_bindings()
    assert {queue: set(types) for queue, types in QUEUE_BINDINGS.items()} == expected

    connection = RecordingConnection()
    management_api = RecordingManagementApi()
    EventPublisher(connection, management_api).declare_topology()
    calls = connection.channel_instance.calls

    bound: dict[str, set[str]] = defaultdict(set)
    for name, kwargs in calls:
        if name == "queue_bind" and kwargs["exchange"] == EventPublisher.exchange:
            assert kwargs["routing_key"] != CATCH_ALL
            bound[kwargs["queue"]].add(kwargs["routing_key"])
    assert dict(bound) == expected
    unbound = {kwargs["queue"] for name, kwargs in calls if name == "queue_unbind"}
    assert unbound == set(expected)
    declared_queues = {
        kwargs["queue"] for name, kwargs in calls if name == "queue_declare"
    }
    assert all(kwargs.get("durable") for name, kwargs in calls if name == "queue_declare")
    assert declared_queues == {
        queue + suffix
        for queue in QUEUE_BINDINGS
        for suffix in ("", ".retry", ".dlq")
    }
    assert management_api.policies == [
        (queue, f"{queue.split('.', 1)[0]}.dead-letter")
        for queue in QUEUE_BINDINGS
    ]
    assert ("confirm_delivery", {}) in calls


class BrokerError(Exception):
    def __init__(self, reply_code: int):
        super().__init__(reply_code)
        self.reply_code = reply_code


class UnbindFailingConnection(RecordingConnection):
    """The first channel is the publisher's main channel; every later one fails to unbind."""

    def __init__(self, reply_code: int):
        super().__init__()
        self.reply_code = reply_code
        self.opened = 0

    def channel(self):
        self.opened += 1
        if self.opened == 1:
            return self.channel_instance
        return FailingUnbindChannel(self.reply_code)


class FailingUnbindChannel:
    is_open = False  # a broker error closes the channel

    def __init__(self, reply_code: int):
        self.reply_code = reply_code

    def queue_unbind(self, **kwargs):
        raise BrokerError(self.reply_code)


def test_nfr_com_02_missing_catch_all_binding_is_not_an_error():
    connection = UnbindFailingConnection(404)
    EventPublisher(connection, RecordingManagementApi()).declare_topology()
    assert any(name == "queue_bind" for name, _ in connection.channel_instance.calls)


def test_nfr_com_02_other_broker_errors_while_unbinding_propagate():
    with pytest.raises(BrokerError):
        EventPublisher(
            UnbindFailingConnection(403),
            RecordingManagementApi(),
        ).declare_topology()
