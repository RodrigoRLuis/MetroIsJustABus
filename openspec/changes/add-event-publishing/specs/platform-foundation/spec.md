# Spec Delta

## ADDED Requirements

### Requirement: Core background tasks run independently

Core SHALL run its background tasks, publishing the outbox and purging it, in one process separate from its API, each task on its own interval. A failure or an unexpected error in one task SHALL be logged and retried on that task's backoff, and SHALL NOT delay, stop or restart another task.

Implements: NFR-AVL-02, NFR-AVL-04

#### Scenario: Publishing fails while the purge is due

- **GIVEN** a broker that cannot be reached, a pending event, and an event published 8 days ago
- **WHEN** the outbox purge falls due
- **THEN** the purge deletes the event published 8 days ago on time
- **AND** core keeps retrying the pending event, which stays pending.

#### Scenario: Unexpected error in one task

- **GIVEN** the outbox purge fails with an unexpected error
- **WHEN** core's background process keeps running
- **THEN** the error is logged at error level with the task's name
- **AND** pending events are still published
- **AND** the purge runs again after its backoff.

#### Scenario: Background process restarted

- **GIVEN** core's background process stopped while events were pending
- **WHEN** it starts again
- **THEN** it publishes the pending events without any manual step.

### Requirement: Core background process health

Core's background process SHALL report healthy to its container healthcheck while no task has failed 5 consecutive runs, and unhealthy within 15 s once a task has, or once the process stops making progress. It SHALL report healthy again after that task succeeds. Core's own `GET /health` SHALL NOT depend on the background process or the broker.

Implements: NFR-OBS-04, NFR-AVL-04, NFR-AVL-02

#### Scenario: Publishing keeps failing

- **GIVEN** a pending event and a broker that refuses every connection
- **WHEN** publishing has failed 5 consecutive runs
- **THEN** the background process's healthcheck fails within 15 s
- **AND** the process keeps running and retrying
- **AND** core's `GET /health` still reports ready.

#### Scenario: Publishing recovers

- **GIVEN** the background process reports unhealthy because publishing kept failing
- **WHEN** the broker is reachable again and the pending event is published
- **THEN** the healthcheck passes again.

#### Scenario: Missing configuration

- **GIVEN** `CORE_DATABASE_URL` or `RABBITMQ_URL` is not set
- **WHEN** the background process starts
- **THEN** it exits with a non-zero status and logs the name of the missing variable, never a value.

### Requirement: Outbox retention

Core SHALL delete each outbox event that has been published for more than 7 days of elapsed time, checking at least every hour, and SHALL never delete an event that is not published.

Implements: NFR-DAT-01

#### Scenario: Purge keeps unpublished and recent events

- **GIVEN** event A published 8 days ago, event B published 6 days ago and event C pending for 30 days
- **WHEN** the outbox purge runs
- **THEN** A is deleted
- **AND** B and C are kept.

#### Scenario: Large number of expired events

- **GIVEN** 2,500 events published more than 7 days ago
- **WHEN** the outbox purge runs
- **THEN** all 2,500 are deleted by the end of that run
- **AND** events committed meanwhile are still published.

#### Scenario: Seven days counted in elapsed time across the change of clocks

- **GIVEN** an event published at `2026-10-18T12:00:00Z` (13:00 in Lisbon)
- **WHEN** the outbox purge runs at `2026-10-25T12:30:00Z` (12:30 in Lisbon, after the change of clocks)
- **THEN** the event is deleted, because 7 days and 30 minutes have elapsed, although the Lisbon clock shows
  less than 7 days.

#### Scenario: Database unavailable during the purge

- **GIVEN** core's database cannot be reached when the outbox purge is due
- **WHEN** the purge runs
- **THEN** it fails without deleting any pending event
- **AND** it runs again after its backoff.

### Requirement: Core data retention policy

Core SHALL document, for each type of data it stores, what ends its active life, how long it is then kept, what happens at the end, what enforces it, and why.

Implements: NFR-DAT-01

#### Scenario: Every core table has a policy

- **WHEN** core's migrations create a table
- **THEN** core's data retention document has a row for that table, with those five items.

### Requirement: Outbox publishing is observable

Core SHALL log one structured line for each published or failed event, with its `event_id`, `event_type` and `correlation_id`. It SHALL log a warning naming the oldest pending event when that event has been pending for more than 60 s, at most once a minute. Publishing logs SHALL NOT contain event data.

Implements: NFR-OBS-01

#### Scenario: Publishing lags

- **GIVEN** a broker that cannot be reached and an event pending for 61 s
- **WHEN** core tries to publish
- **THEN** it logs a warning with that event's `event_id`, `correlation_id` and age
- **AND** it does not repeat the warning within the next minute.

#### Scenario: Publishing keeps up

- **GIVEN** the oldest pending event has been pending for 59 s
- **WHEN** core publishes
- **THEN** no lag warning is logged.

#### Scenario: Event data stays out of the logs

- **WHEN** core publishes a `core.account.deleted` event
- **THEN** its log line has the `event_id`, `event_type` and `correlation_id`
- **AND** no field of the event's `data`.

### Requirement: Published messages carry their event type

Core SHALL send each event it publishes from its outbox with the event's `event_type` as the AMQP message type.

Implements: FR-NET-06, FR-DIS-06, NFR-OBS-01

#### Scenario: Message carries the event type

- **WHEN** core publishes an event of type `core.trip.cancelled`
- **THEN** the delivered message's type is `core.trip.cancelled`.

## MODIFIED Requirements

### Requirement: Publish committed events from the outbox

Core SHALL publish every event in its outbox whose state change committed, in `occurred_at` order, as a persistent message with publisher confirms and `mandatory=True`. It SHALL mark an event as published only after the broker confirms it, keep the event pending when the publish fails, publish no later event before it from the same process, and never publish an event whose transaction rolled back.

Implements: NFR-REL-02, NFR-COM-05, NFR-COM-06, FR-NET-06, FR-DIS-06

#### Scenario: Committed change reaches the broker

- **GIVEN** core has committed a change together with its `core.disruption.registered` event in the outbox
- **WHEN** the outbox is published
- **THEN** the event is delivered to `notification.core-events.v1`
- **AND** the outbox records the event as published.

#### Scenario: Network change reaches its consumer

- **GIVEN** staff created a stop and core committed its `core.stop.created` event in the outbox
- **WHEN** the outbox is published
- **THEN** the event is delivered to `notification.core-events.v1` and not to `ticketing.core-events.v1`
- **AND** the outbox records the event as published.

#### Scenario: Rolled-back change publishes nothing

- **GIVEN** a change whose transaction rolls back after its event was written to the outbox
- **WHEN** the outbox is published
- **THEN** no message for that change reaches the broker.

#### Scenario: Broker unavailable

- **GIVEN** an event pending in the outbox and a broker that cannot be reached
- **WHEN** core tries to publish the event
- **THEN** the event stays pending in the outbox
- **AND** it is published once the broker is reachable again.

#### Scenario: Broker returns the event as unroutable

- **GIVEN** an event whose routing key has no bound queue
- **WHEN** core publishes it and the broker returns it
- **THEN** the event stays pending in the outbox and the failure is logged at error level with its `event_id`.

#### Scenario: Failed event holds back later events

- **GIVEN** pending events E1 and then E2, and a broker that nacks E1
- **WHEN** the outbox is published
- **THEN** both stay pending and E2 is not published
- **AND** once the broker accepts E1, E1 is published and then E2.

#### Scenario: Restart after the confirm and before the event is marked published

- **GIVEN** the broker confirmed an event
- **WHEN** core's publishing process stops before it records the event as published
- **THEN** on restart it publishes the event again with the same `event_id`
- **AND** each consumer applies its effect once.

#### Scenario: Two publishing processes at once

- **GIVEN** 50 pending events and two core publishing processes running against the same outbox, as during a
  deployment
- **WHEN** both publish
- **THEN** each event is delivered to its consumer queue once
- **AND** each event is marked published once.

#### Scenario: Backlog pending since before publishing started

- **GIVEN** events that have been pending for days, written before core published its outbox
- **WHEN** core's publishing process starts for the first time
- **THEN** it publishes all of them in `occurred_at` order and marks them published.

#### Scenario: Events published in occurred_at order across the change of clocks

- **GIVEN** two pending events with `occurred_at` `2026-10-25T01:30:00+01:00` (00:30Z) and
  `2026-10-25T01:10:00+00:00` (01:10Z)
- **WHEN** the outbox is published
- **THEN** the 00:30Z event is published first, although its local clock time is later.

### Requirement: Bounded retries when publishing the outbox

Core's outbox publishing SHALL wait at most 2 s per broker connection attempt, and SHALL treat a publish as failed when the broker nacks or returns the event, keeps it blocked for 30 s, or loses the connection before the confirm. It SHALL retry a failed publish after 1, 2, 4 and 8 s and then every 8 s until it succeeds, leaving every unpublished event pending, without stopping core's other background tasks.

Implements: NFR-COM-05, NFR-AVL-04

#### Scenario: Broker recovers during the backoff

- **GIVEN** a pending event and a broker that refuses the first two connection attempts
- **WHEN** core publishes the outbox
- **THEN** it retries after 1 and 2 s and publishes the event on the third attempt.

#### Scenario: Broker stays unavailable

- **GIVEN** a pending event and a broker that refuses every connection
- **WHEN** core publishes the outbox
- **THEN** it retries after 1, 2, 4 and 8 s, and then every 8 s
- **AND** the event is still pending
- **AND** core's background process keeps running.

#### Scenario: Broker blocks publishing or drops the connection before the confirm

- **GIVEN** a pending event
- **WHEN** the broker keeps publishing blocked for 30 s, or the connection is lost while core waits for the
  confirm
- **THEN** the publish fails, the event stays pending, and core retries it on a new connection after the
  backoff.
