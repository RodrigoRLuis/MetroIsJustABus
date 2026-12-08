"""Who a consumed core event concerns, and as which event type of interest (ADR-010; TD-001 to
TD-003 of add-notification-matching-and-delivery). Pure functions: no SQL and no broker.

Matching reads only the line, stop and trip ids that the event's data names. Notification keeps no
copy of the network and never calls core (ADR-010).
"""

import uuid

from notification.events.contract import Event

# A subscription target: line, stop or trip, and its id (add-subscriptions-and-preferences).
Target = tuple[str, uuid.UUID]

TRIP_INTEREST = {
    "core.trip.delayed": "delay",
    "core.trip.cancelled": "cancellation",
    "core.trip.diverted": "diversion",
    "core.trip.withdrawn": "schedule_change",
}
SCHEDULE_CHANGES = (
    "core.schedule.published",
    "core.schedule.withdrawn",
    "core.line.updated",
    "core.line.deactivated",
    "core.stop.updated",
    "core.stop.deactivated",
)


def caused_by_disruption(event: Event) -> bool:
    # The disruption's own event reaches every subscriber of its expanded scope, which includes
    # this trip (TD-002, confirmed by the core owner on #43).
    is_trip = event.event_type.startswith("core.trip.")
    return is_trip and event.data.get("cause_disruption_id") is not None


def targets_of(event: Event) -> tuple[Target, ...]:
    """The lines, stops and trips the event names, each once (TD-001)."""
    data = event.data
    event_type = event.event_type
    if caused_by_disruption(event):
        return ()
    if event_type.startswith("core.trip."):
        named = [("trip", data["trip_id"]), ("line", data["line_id"])]
        for stop in data["stops"]:
            named.append(("stop", stop["stop_id"]))
            if stop["alternative_stop_id"] is not None:
                named.append(("stop", stop["alternative_stop_id"]))
    elif event_type.startswith("core.disruption."):
        named = (
            [("line", line_id) for line_id in data["line_ids"]]
            + [("stop", stop_id) for stop_id in data["stop_ids"]]
            + [("trip", trip_id) for trip_id in data["trip_ids"]]
        )
    elif event_type.startswith("core.schedule."):
        named = [("line", data["line_id"])]
    elif event_type in ("core.line.updated", "core.line.deactivated"):
        named = [("line", data["line_id"])] + [("stop", stop["stop_id"]) for stop in data["stops"]]
    elif event_type in ("core.stop.updated", "core.stop.deactivated"):
        named = [("stop", data["stop_id"])]
    else:
        # core.account.deleted is cleanup; nobody can be subscribed to a line or stop being created.
        return ()
    return tuple(dict.fromkeys((kind, uuid.UUID(target_id)) for kind, target_id in named))


def interest_of(event: Event) -> str | None:
    """The event type of interest that preferences name, or None for no notification (TD-003)."""
    event_type = event.event_type
    if caused_by_disruption(event):
        return None
    if event_type == "core.trip.reinstated":
        # Without a cause, a schedule brought the trip back. Inside an open cancellation core sends
        # it with status cancelled, so the snapshot's status decides, not the event's name.
        return "cancellation" if event.data["status"] == "cancelled" else "schedule_change"
    if event_type in TRIP_INTEREST:
        return TRIP_INTEREST[event_type]
    if event_type.startswith("core.disruption."):
        # The contract's disruption types are named as the event types of interest.
        return event.data["type"]
    if event_type in SCHEDULE_CHANGES:
        return "schedule_change"
    # core.trip.updated is a capacity change only; account deletion and creations notify nobody.
    return None
