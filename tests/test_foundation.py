import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "shared"))
sys.path.insert(0, str(Path(__file__).parents[1] / "core"))
sys.path.insert(0, str(Path(__file__).parents[1] / "ticketing"))

from platform_common.events import event_envelope, serialize_event
from platform_common.runtime import ConfigurationError, required_env
from testsupport import contracts
from ticketing.backfill import CoreBackfillClient, DependencyUnavailable


def test_event_envelope_contains_required_identity():
    example = contracts.load(
        contracts.CONTRACTS / "events" / "core.trip.cancelled-v1.schema.json"
    )["examples"][0]
    event = event_envelope(
        "core.trip.cancelled", example["data"], "correlation", producer="core"
    )
    assert set(event) == {
        "event_id",
        "event_type",
        "event_version",
        "occurred_at",
        "producer",
        "correlation_id",
        "data",
    }
    assert event["producer"] == "core"
    assert json.loads(serialize_event(event))["event_type"] == "core.trip.cancelled"


def test_required_env_rejects_missing(monkeypatch):
    monkeypatch.delenv("REQUIRED_TEST_VALUE", raising=False)
    with pytest.raises(ConfigurationError):
        required_env("REQUIRED_TEST_VALUE")


def test_core_backfill_retries_and_returns_dependency_error():
    client = CoreBackfillClient("http://127.0.0.1:1", timeout=0.01, attempts=1)
    with pytest.raises(DependencyUnavailable):
        client.get_trip("trip", "correlation")
