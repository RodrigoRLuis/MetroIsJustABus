"""Declarative broker bindings follow the event contracts (NFR-COM-02, NFR-COM-03)."""

import json
from collections import defaultdict
from pathlib import Path

from core.messaging import EventPublisher
from testsupport import contracts

ROOT = Path(__file__).resolve().parents[1]
DEFINITIONS_PATH = ROOT / "infra" / "rabbitmq" / "definitions.json"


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


def test_nfr_com_02_declarative_definitions_match_event_contracts():
    expected = contract_bindings()
    definitions = json.loads(DEFINITIONS_PATH.read_text(encoding="utf-8"))

    exchanges = {item["name"]: item for item in definitions["exchanges"]}
    assert exchanges[EventPublisher.exchange]["type"] == "topic"
    assert exchanges[EventPublisher.exchange]["durable"] is True

    queues = {item["name"]: item for item in definitions["queues"]}
    expected_queues = {
        queue + suffix
        for queue in expected
        for suffix in ("", ".retry", ".dlq")
    }
    assert set(queues) == expected_queues
    assert all(queue["durable"] is True for queue in queues.values())

    bound: dict[str, set[str]] = defaultdict(set)
    for binding in definitions["bindings"]:
        if binding["source"] == EventPublisher.exchange:
            assert binding["routing_key"] != "#"
            bound[binding["destination"]].add(binding["routing_key"])
    assert dict(bound) == expected

    policies = {item["name"]: item for item in definitions["policies"]}
    assert policies["ticketing-dead-letter"]["definition"] == {
        "dead-letter-exchange": "ticketing.dead-letter"
    }
    assert policies["notification-dead-letter"]["definition"] == {
        "dead-letter-exchange": "notification.dead-letter"
    }
