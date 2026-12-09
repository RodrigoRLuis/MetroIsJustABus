# ADR-011: Notification Matches Subscribers on the Relations Carried in Core Events

- Status: Accepted
- Date: 2026-12-07, updated and accepted on 2026-12-08 with the core owner's answers on #43
- Number: approved on #43 as ADR-010; renumbered on 2026-12-09, when #126 gave 010 to staff ticket
  consultation on `main`

## Context

FR-NOT-01 asks notification to find the passengers affected by a change, including indirect matches: a trip
cancellation must reach passengers subscribed to the trip's line or stops, not only to the trip. Subscriptions
name a line, a stop or a trip (#81). To match indirectly, notification needs relations such as the trip's line,
the trip's stops and the line's stops. Notification never calls core and never reads core's database (ADR-001,
NFR-ARC-04). The project context left open where those relations come from: carried in core events, a local copy
fed by events, or entered in notification. It asks for the decision to be agreed with the team and recorded as
an ADR (issue #43).

Core's events already carry full snapshots (TD-012 of `add-core-schema-and-contracts`):

- a trip event carries the trip with its `line_id` and its stops, including any alternative stop, and an
  optional `cause_disruption_id`;
- a disruption event carries the disruption with its expanded `line_ids`, `stop_ids` and `trip_ids`;
- a line event carries the line with its stop sequence;
- a schedule event carries its `line_id`;
- a stop event carries the stop only.

Core's TD-012 also states that `cause_disruption_id` lets notification treat one disruption and the trip events
it causes as a single relevant change (FR-NOT-03).

## Decision

- Notification matches each change only on the lines, stops and trips that the event's data names. It keeps no
  copy of the network, and it adds no contract, no event and no communication path.
- The targets of each event family are:
  - a trip: the trip, its line, and every stop it serves or is diverted to;
  - a disruption: every line, stop and trip in its expanded scope;
  - a schedule: its line;
  - a line: the line and every stop in its sequence;
  - a stop: the stop.
- A trip event that carries `cause_disruption_id` notifies nobody on its own. The disruption's event reaches
  every subscriber in its expanded scope, so each passenger is notified once per disruption.
- Core keeps its event contracts as they are. A breaking change to the fields above needs a coordinated change
  to notification, as any contract change does (invariant 12).

## Consequences

- Indirect matching works from the first event notification consumes, including after a restart or on a new
  database, because nothing has to be loaded first.
- A stop event reaches only the stop's subscribers, because the stop snapshot names no line. Passengers
  subscribed to a line are not told about a change to one of its stops unless core also publishes a line or
  trip event for it. This is accepted for the final delivery.
- Every trip event with a `cause_disruption_id` is about a trip in that disruption's `trip_ids`, as the core
  owner confirmed on 2026-12-08. `trip_ids` holds every trip the disruption has ever affected, because core never
  removes a trip from it (TD-006 of `add-disruption-management`). A trip that leaves a shortened window gets a
  trip event with the cause and stays in `trip_ids`, so the disruption's own event reaches its subscribers. A
  trip that a schedule generates later inside the window is linked with `core.trip.scheduled`, which notification
  does not receive; the disruption's next event reaches its subscribers.
- A line edit that changes travel times recomputes the line's trips that have not started, and core writes
  `core.trip.scheduled` for them, which only ticketing receives (TD-008 of `add-schedules-and-trips`).
  Notification hears about the edit once, through `core.line.updated`. It reaches the subscribers of the line and
  of its stops, but not passengers subscribed only to one of those trips. This limit is accepted, as the core
  owner asked.
- A subscription to an id that core never names in an event never matches, as #81's TD-005 already accepts.
- If line subscribers must later hear about changes to their stops, this ADR can be superseded by a local copy
  of line and stop relations fed by line events, without changing the contracts.
- The decision affects notification and core. It needs the approval of the core owner, who owns the events and
  their snapshots, and of the notification owner. The core owner agreed on 2026-12-08
  ([#43](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/43#issuecomment-7529235193)), and confirmed that
  no contract change is needed.

## Alternatives

- **A local copy of lines, stops and trips fed by core's events.** Rejected for now. Notification would keep and
  order a second copy of the network. It could not backfill a gap, because it cannot call core, and the
  only gain would be the stop-to-line direction.
- **Relations entered in notification by staff.** Rejected: it duplicates core's data by hand, and it would drift
  from core.
- **Core resolves the affected passengers.** Rejected: core does not hold subscriptions (FR-SUB belongs to
  notification), and it would need a call to notification, which the architecture forbids.
