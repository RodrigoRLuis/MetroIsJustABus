"""Who each core event concerns and as which event type of interest, without a database
(FR-NOT-01, FR-NOT-03, FR-SUB-03; ADR-011, TD-001 to TD-003 of
add-notification-matching-and-delivery)."""

import copy
import uuid
from uuid import UUID

import pytest

from notification.events.contract import load_contracts, parse
from notification.events.matching import interest_of, targets_of
from testsupport.core_events import body, core_event

TRIP_TYPES = (
    "core.trip.delayed",
    "core.trip.cancelled",
    "core.trip.diverted",
    "core.trip.reinstated",
    "core.trip.updated",
    "core.trip.withdrawn",
)
DISRUPTION_TYPES = (
    "core.disruption.registered",
    "core.disruption.updated",
    "core.disruption.resolved",
    "core.disruption.withdrawn",
)
# Every event type routed to notification, with its contract's example data, except that trip
# events carry no cause (#81's TD-003 as changed by TD-003 of this change).
INTEREST = {
    "core.trip.delayed": "delay",
    "core.trip.cancelled": "cancellation",
    "core.trip.diverted": "diversion",
    "core.trip.withdrawn": "schedule_change",
    # The example's status is scheduled: a trip that a schedule brought back runs again.
    "core.trip.reinstated": "schedule_change",
    # Written only for a capacity change.
    "core.trip.updated": None,
    "core.schedule.published": "schedule_change",
    "core.schedule.withdrawn": "schedule_change",
    "core.line.updated": "schedule_change",
    "core.line.deactivated": "schedule_change",
    "core.stop.updated": "schedule_change",
    "core.stop.deactivated": "schedule_change",
    "core.line.created": None,
    "core.stop.created": None,
    "core.account.deleted": None,
    # Each disruption example is a diversion; every type is checked on its own below.
    **{event_type: "diversion" for event_type in DISRUPTION_TYPES},
}


def example_data(event_type: str, version: int = 1) -> dict:
    return copy.deepcopy(core_event(event_type, version=version)["data"])


def event(event_type: str, data: dict | None = None, version: int = 1):
    return parse(body(core_event(event_type, version=version, data=data)))


def uncaused(event_type: str) -> dict:
    data = example_data(event_type)
    data.pop("cause_disruption_id", None)
    return data


def handled_examples():
    for (event_type, version), _ in sorted(load_contracts().validators.items()):
        yield pytest.param(event_type, version, id=f"{event_type}-v{version}")


@pytest.mark.parametrize("event_type", TRIP_TYPES)
def test_fr_not_01_trip_targets_trip_line_and_stops(event_type):
    data = uncaused(event_type)
    for stop in data["stops"]:
        stop["alternative_stop_id"] = None

    targets = targets_of(event(event_type, data))

    assert targets == (
        ("trip", UUID(data["trip_id"])),
        ("line", UUID(data["line_id"])),
        *(("stop", UUID(stop["stop_id"])) for stop in data["stops"]),
    )


def test_fr_not_01_diverted_trip_targets_alternative_stop():
    data = uncaused("core.trip.diverted")
    skipped = next(stop for stop in data["stops"] if stop["not_served"])
    alternative = uuid.uuid4()
    skipped["alternative_stop_id"] = str(alternative)

    targets = targets_of(event("core.trip.diverted", data))

    # The stop it no longer serves and the one it serves instead are both named.
    assert ("stop", UUID(skipped["stop_id"])) in targets
    assert ("stop", alternative) in targets
    assert len(targets) == len(set(targets)) == 2 + len(data["stops"]) + 1


def test_fr_not_01_alternative_stop_on_the_route_is_targeted_once():
    # In the contract's example the alternative stop is another stop of the same trip.
    data = uncaused("core.trip.diverted")

    targets = targets_of(event("core.trip.diverted", data))

    stop_ids = [UUID(stop["stop_id"]) for stop in data["stops"]]
    assert targets == (
        ("trip", UUID(data["trip_id"])),
        ("line", UUID(data["line_id"])),
        *(("stop", stop_id) for stop_id in stop_ids),
    )


@pytest.mark.parametrize("event_type", DISRUPTION_TYPES)
def test_fr_not_01_disruption_targets_expanded_scope(event_type):
    lines = [uuid.uuid4() for _ in range(2)]
    stops = [uuid.uuid4()]
    trips = [uuid.uuid4() for _ in range(3)]
    data = example_data(event_type)
    data["line_ids"] = [str(line_id) for line_id in lines]
    data["stop_ids"] = [str(stop_id) for stop_id in stops]
    data["trip_ids"] = [str(trip_id) for trip_id in trips]

    targets = targets_of(event(event_type, data))

    assert targets == (
        *(("line", line_id) for line_id in lines),
        *(("stop", stop_id) for stop_id in stops),
        *(("trip", trip_id) for trip_id in trips),
    )


@pytest.mark.parametrize("version", [1, 2])
def test_fr_not_01_schedule_line_and_stop_targets(version):
    schedule = example_data("core.schedule.published")
    for event_type in ("core.schedule.published", "core.schedule.withdrawn"):
        assert targets_of(event(event_type, schedule)) == (("line", UUID(schedule["line_id"])),)

    line = example_data("core.line.updated", version)
    for event_type in ("core.line.updated", "core.line.deactivated"):
        assert targets_of(event(event_type, line, version)) == (
            ("line", UUID(line["line_id"])),
            *(("stop", UUID(stop["stop_id"])) for stop in line["stops"]),
        )

    stop = example_data("core.stop.updated", version)
    for event_type in ("core.stop.updated", "core.stop.deactivated"):
        assert targets_of(event(event_type, stop, version)) == (("stop", UUID(stop["stop_id"])),)

    # Nobody can be subscribed to what is being created, and account deletion is cleanup.
    for event_type in ("core.line.created", "core.stop.created"):
        assert targets_of(event(event_type, version=version)) == ()
    assert targets_of(event("core.account.deleted")) == ()


@pytest.mark.parametrize("event_type", TRIP_TYPES)
def test_fr_not_03_trip_event_caused_by_disruption_targets_nothing(event_type):
    data = uncaused(event_type)
    data["cause_disruption_id"] = str(uuid.uuid4())

    consumed = event(event_type, data)

    assert targets_of(consumed) == ()
    assert interest_of(consumed) is None


def test_fr_sub_03_event_type_of_interest_per_core_event():
    assert set(INTEREST) == load_contracts().event_types
    for event_type, expected in INTEREST.items():
        data = uncaused(event_type) if event_type in TRIP_TYPES else None
        assert interest_of(event(event_type, data)) == expected, event_type

    for event_type in DISRUPTION_TYPES:
        for disruption_type in ("delay", "cancellation", "diversion"):
            data = example_data(event_type)
            data["type"] = disruption_type
            if disruption_type == "delay":
                data["delay_minutes"], data["delay_from_sequence"] = 10, 1
            assert interest_of(event(event_type, data)) == disruption_type, event_type


def test_fr_sub_03_reinstated_trip_interest_follows_its_status():
    data = uncaused("core.trip.reinstated")

    data["status"] = "cancelled"
    assert interest_of(event("core.trip.reinstated", data)) == "cancellation"
    data["status"] = "scheduled"
    assert interest_of(event("core.trip.reinstated", data)) == "schedule_change"
    data["cause_disruption_id"] = str(uuid.uuid4())
    assert interest_of(event("core.trip.reinstated", data)) is None


@pytest.mark.parametrize("event_type, version", handled_examples())
def test_fr_not_01_every_contract_example_targets_lines_stops_or_trips(event_type, version):
    as_published = core_event(event_type, version=version)["data"]
    without_cause = {k: v for k, v in as_published.items() if k != "cause_disruption_id"}
    for data in (as_published, without_cause):
        targets = targets_of(event(event_type, data, version))

        assert {kind for kind, _ in targets} <= {"line", "stop", "trip"}
        assert all(isinstance(target_id, UUID) for _, target_id in targets)
        assert len(targets) == len(set(targets))
