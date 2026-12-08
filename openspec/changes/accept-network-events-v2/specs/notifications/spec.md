## ADDED Requirements

### Requirement: Accept version 2 of network events

Notification SHALL accept `event_version` 1 and 2 of the `core.stop.*` and `core.line.*` events routed to it,
validate each against the contract of its own type and version, and process a valid one like any other event.
It SHALL reject any other version of these types without requeue.

Implements: FR-NET-06, NFR-COM-03, NFR-COM-06, NFR-COM-08, NFR-SEC-08, NFR-TST-04

#### Scenario: Version 2 line change from core

- **WHEN** core publishes a `core.line.updated` event with `event_version` 2 and `line-v2` data
- **THEN** the worker processes it and records its `event_id`
- **AND** the newest known change of that line moves to the event's `occurred_at`.

#### Scenario: Version 1 network event

- **WHEN** a `core.stop.updated` event with `event_version` 1 and `stop-v1` data arrives
- **THEN** the worker processes it.

#### Scenario: Version 2 event that breaks its contract

- **WHEN** a `core.line.updated` event with `event_version` 2 has a stop without `travel_minutes`, or a
  `core.stop.updated` event with `event_version` 2 has no number in `latitude`
- **THEN** the worker rejects it without requeue, with a reason that names the field and the rule but not the
  value
- **AND** it processes the next event.

#### Scenario: Version notification does not handle

- **WHEN** a `core.stop.updated` event has `event_version` 3
- **THEN** the worker rejects it without requeue, with the reason `event_version: enum [1, 2]`.

#### Scenario: Version 2 event delivered twice

- **WHEN** the same `core.stop.updated` event with `event_version` 2 is delivered twice
- **THEN** its effect is applied once and the second delivery is recorded as a duplicate.

### Requirement: Serve version 2 line and stop snapshots in the history

The notification history SHALL return a line or stop notification with the `event_version` of the core event
that caused it, and with a snapshot that follows that version's data schema: `line-v1` or `stop-v1` for
version 1, `line-v2` or `stop-v2` for version 2.

Implements: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01

#### Scenario: Version 2 line notification

- **GIVEN** a notification stored for the passenger from a `core.line.updated` event with `event_version` 2
- **WHEN** the passenger reads it
- **THEN** it has `event_version` 2, its snapshot holds each stop's `travel_minutes`, and the response follows
  `notification-v1.yaml`.

#### Scenario: Another passenger's version 2 notification

- **GIVEN** a notification from a `core.stop.updated` event with `event_version` 2, stored for another
  passenger
- **WHEN** the passenger asks for it by id
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`.

## MODIFIED Requirements

### Requirement: Reject malformed events without blocking the queue

Notification SHALL validate every message against its event contract in `contracts/events/`: the envelope, an
`event_version` that notification handles for that event type, and the data schema of an event type routed to
notification at that version. Notification SHALL ignore fields that the contract does not define. A message
that fails validation SHALL be rejected without requeue and logged at error level with the reason and its
`event_id` when it has one, and the events after it SHALL still be processed.

Implements: NFR-COM-03, NFR-SEC-08, NFR-COM-08

#### Scenario: Malformed message between valid events

- **GIVEN** the queue holds a valid event, then a message that is not JSON, then another valid event
- **WHEN** the worker consumes them
- **THEN** both valid events are processed
- **AND** the malformed message is removed from the queue and an error log line states the reason.

#### Scenario: Message that does not follow its contract

- **WHEN** a message names an unknown event type or one not routed to notification (`core.trip.scheduled`),
  has an `event_version` that notification does not handle for its type, has an `event_id` that is not a
  UUID or an `occurred_at` that is not a date-time, or has data without a required field
- **THEN** the worker rejects it without requeue and processes the next event.

#### Scenario: A later version of an event contract exists

- **GIVEN** `contracts/events/` holds `core.trip.updated-v2.schema.json` next to its v1
- **WHEN** a `core.trip.updated` event with `event_version` 1 arrives, and then one with `event_version` 2
- **THEN** the worker processes the v1 event
- **AND** it rejects the v2 event without requeue, with the reason `event_version: const 1`.

#### Scenario: Fields the contract does not define

- **WHEN** a valid event carries an envelope field or a data field that its contract does not define
- **THEN** notification processes the event and ignores the field.
