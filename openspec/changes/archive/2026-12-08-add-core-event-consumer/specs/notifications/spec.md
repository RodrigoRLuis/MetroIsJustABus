# Spec Delta

## ADDED Requirements

### Requirement: Consume core events without losing them

Notification SHALL consume the core events that core routes to its queue `notification.core-events.v1` and
SHALL acknowledge an event only after its outcome is committed in the notification database. An event that is
published while notification is stopped, restarting, or unable to reach its database or the broker SHALL stay
in the queue and SHALL be processed once notification recovers. Retries SHALL be bounded.

Implements: FR-NOT-05, NFR-COM-02, NFR-COM-05, NFR-AVL-04

#### Scenario: Events published while notification is stopped

- **GIVEN** the notification worker is stopped
- **WHEN** core publishes three events routed to notification
- **THEN** the events wait in the durable queue
- **AND** when the worker starts, it processes all three and the queue is empty.

#### Scenario: Worker restarts in the middle of the queue

- **GIVEN** five events in the queue and a worker that stops after it has processed two of them
- **WHEN** the worker starts again
- **THEN** it processes the remaining three, and each of the five events is processed once.

#### Scenario: Database unavailable

- **GIVEN** the notification database cannot be reached
- **WHEN** the worker receives an event
- **THEN** it retries the event after 1, 2, 4 and 8 s, each attempt limited to 2 s
- **AND** after the last failed attempt it returns the event to the queue unacknowledged and exits with a
  non-zero status, so that the container restarts
- **AND** the event is processed once the database is reachable again.

#### Scenario: Broker connection lost

- **GIVEN** a running worker
- **WHEN** its connection to the broker is lost
- **THEN** it reconnects, retrying after 1, 2, 4 and 8 s, and resumes consuming
- **AND** if the broker is still unreachable after the last attempt, the worker exits with a non-zero status.

### Requirement: Process each event at most once

Notification SHALL record the `event_id` of every event it processes in the same transaction as the event's
effect, and SHALL acknowledge a repeated event without applying it again.

Implements: NFR-COM-06

#### Scenario: Duplicate event

- **WHEN** the same event, with the same `event_id`, is delivered twice
- **THEN** its effect is applied once
- **AND** both deliveries are acknowledged.

#### Scenario: Connection lost after commit and before acknowledgement

- **GIVEN** the worker has committed an event's outcome
- **WHEN** its broker connection is lost before it acknowledges the event
- **THEN** the broker delivers the event again
- **AND** the worker acknowledges it without applying it a second time.

### Requirement: Ignore stale changes

For each line, stop, trip, schedule and disruption, notification SHALL keep the `occurred_at` of the newest
change it has consumed. An event whose `occurred_at` is earlier than that SHALL be recorded as processed and
acknowledged, and SHALL have no other effect. Notification SHALL compare these instants in UTC, and SHALL treat
an event with the same `occurred_at` as the newest change as not stale.

Implements: NFR-REL-06, NFR-DAT-03

#### Scenario: Older change arrives after a newer one

- **GIVEN** notification has consumed `core.trip.cancelled` for a trip, with `occurred_at` 10:05Z
- **WHEN** `core.trip.delayed` for the same trip arrives with `occurred_at` 10:00Z
- **THEN** notification records the delayed event as stale
- **AND** the newest change for that trip stays at 10:05Z.

#### Scenario: Changes during the night the clocks go back

- **GIVEN** notification has consumed a change to a trip that runs past midnight (service day 2026-10-24, stop
  times up to `24:35`), with `occurred_at` `2026-10-25T01:30:00+01:00`, which is 00:30Z
- **WHEN** a change to the same trip arrives with `occurred_at` `2026-10-25T01:10:00+00:00`, which is 01:10Z
- **THEN** notification treats the second change as the newer one, although its local clock time is earlier.

#### Scenario: Older change to another resource

- **GIVEN** notification has consumed a change to a trip
- **WHEN** an older change arrives for another trip or for the trip's line
- **THEN** that change is not stale.

### Requirement: Reject malformed events without blocking the queue

Notification SHALL validate every message against its event contract in `contracts/events/`: the envelope,
`event_version` 1, and the data schema of an event type routed to notification. Notification SHALL ignore
fields that the contract does not define. A message that fails validation SHALL be rejected without requeue
and logged at error level with the reason and its `event_id` when it has one, and the events after it SHALL
still be processed.

Implements: NFR-COM-03, NFR-SEC-08, NFR-COM-08

#### Scenario: Malformed message between valid events

- **GIVEN** the queue holds a valid event, then a message that is not JSON, then another valid event
- **WHEN** the worker consumes them
- **THEN** both valid events are processed
- **AND** the malformed message is removed from the queue and an error log line states the reason.

#### Scenario: Message that does not follow its contract

- **WHEN** a message names an unknown event type or one not routed to notification (`core.trip.scheduled`),
  has `event_version` 2, has an `event_id` that is not a UUID or an `occurred_at` that is not a date-time, or
  has data without a required field
- **THEN** the worker rejects it without requeue and processes the next event.

#### Scenario: A later version of an event contract exists

- **GIVEN** `contracts/events/` holds `core.line.updated-v2.schema.json` next to its v1
- **WHEN** a `core.line.updated` event with `event_version` 1 arrives, and then one with `event_version` 2
- **THEN** the worker processes the v1 event
- **AND** it rejects the v2 event without requeue, with the reason `event_version: const 1`.

#### Scenario: Fields the contract does not define

- **WHEN** a valid event carries an envelope field or a data field that its contract does not define
- **THEN** notification processes the event and ignores the field.

### Requirement: Delete an account's notification data with the account

When notification consumes `core.account.deleted`, it SHALL delete that account's subscriptions,
notification preferences and notifications in the same transaction as the event's processed record. It SHALL
keep no record of the account id, and its logs SHALL NOT contain the account id.

Implements: FR-ACC-05, NFR-DAT-01, NFR-SEC-06

#### Scenario: Account deleted

- **GIVEN** two passengers, each with subscriptions, preferences and notifications
- **WHEN** `core.account.deleted` arrives for one of them
- **THEN** that passenger's subscriptions, preferences and notifications are deleted
- **AND** the other passenger's data is unchanged
- **AND** no log line contains the deleted account id.

#### Scenario: Account deletion delivered twice

- **WHEN** the same `core.account.deleted` event is delivered again
- **THEN** nothing more is deleted and the event is acknowledged.

#### Scenario: Database fails during the deletion

- **WHEN** the database fails after some of the account's rows were deleted and before the commit
- **THEN** none of the account's rows are deleted
- **AND** the event stays in the queue and is retried.

### Requirement: Keep notification failures away from other functions

The notification API SHALL NOT depend on the broker or on the worker, and a stopped or failing worker SHALL NOT
affect core's publishing or any other component. The worker SHALL report itself healthy to the container
orchestration only while it is consuming, and SHALL log every event outcome as a JSON line with the event's
`correlation_id`, event type and `event_id`.

Implements: NFR-AVL-01, NFR-OBS-01, NFR-OBS-03, NFR-OBS-04

#### Scenario: Worker stopped

- **GIVEN** the notification worker is stopped
- **WHEN** core publishes an event and a passenger reads their notification history
- **THEN** core's publish succeeds and the event waits in the queue
- **AND** the notification API answers the passenger as usual.

#### Scenario: Broker down

- **WHEN** the broker is down while the notification API starts or runs
- **THEN** the notification API starts and answers, because it neither uses nor waits for the broker.

#### Scenario: Worker cannot make progress

- **WHEN** the worker has not consumed or waited on its queue for 15 s, for example while it retries an
  unreachable database
- **THEN** its healthcheck reports it unhealthy.

#### Scenario: Event outcome logged

- **WHEN** the worker processes, skips or rejects an event
- **THEN** it writes one JSON log line with the outcome, the event type, the `event_id` and the event's
  `correlation_id`.
