## ADDED Requirements

### Requirement: Accept version 2 of schedule events

Notification SHALL accept `event_version` 1 and 2 of the `core.schedule.published` and `core.schedule.withdrawn`
events, validate each against the contract of its own type and version, and process a valid one like any other
event. It SHALL reject any other version of these types without requeue.

Implements: FR-NET-06, NFR-COM-03, NFR-COM-06, NFR-COM-08, NFR-SEC-08, NFR-TST-04

#### Scenario: Version 2 schedule publication from core

- **WHEN** core publishes a `core.schedule.published` event with `event_version` 2 and `schedule-summary-v2` data
- **THEN** the worker processes it and records its `event_id`
- **AND** the newest known change of that schedule moves to the event's `occurred_at`.

#### Scenario: Version 1 schedule event

- **WHEN** a `core.schedule.withdrawn` event with `event_version` 1 and `schedule-summary-v1` data arrives
- **THEN** the worker processes it.

#### Scenario: Version 2 schedule event that breaks its contract

- **WHEN** a `core.schedule.published` event with `event_version` 2 has data without `line_id`
- **THEN** the worker rejects it without requeue, with the reason `data: required line_id`
- **AND** it processes the next event.

#### Scenario: Schedule event version notification does not handle

- **WHEN** a `core.schedule.withdrawn` event has `event_version` 3
- **THEN** the worker rejects it without requeue, with the reason `event_version: enum [1, 2]`.

#### Scenario: Version 2 schedule event delivered twice

- **WHEN** the same `core.schedule.published` event with `event_version` 2 is delivered twice
- **THEN** its effect is applied once and the second delivery is recorded as a duplicate.

### Requirement: Serve version 2 schedule snapshots in the history

The notification history SHALL return a schedule notification with the `event_version` of the core event that
caused it, and with a snapshot that follows that version's data schema: `schedule-summary-v1` for version 1,
`schedule-summary-v2` for version 2.

Implements: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01

#### Scenario: Version 2 schedule notification

- **GIVEN** a notification stored for the passenger from a `core.schedule.published` event with `event_version` 2
- **WHEN** the passenger reads it
- **THEN** it has `event_version` 2, its snapshot has no `outdated`, and the response follows
  `notification-v1.yaml`.

#### Scenario: Another passenger's version 2 schedule notification

- **GIVEN** a notification from a `core.schedule.withdrawn` event with `event_version` 2, stored for another
  passenger
- **WHEN** the passenger asks for it by id
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`.
