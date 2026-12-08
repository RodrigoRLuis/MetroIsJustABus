# Spec Delta

## ADDED Requirements

### Requirement: Publish committed events from the outbox

Core SHALL publish every event in its outbox whose state change committed, in `occurred_at` order, as a persistent message with publisher confirms and `mandatory=True`. It SHALL mark an event as published only after the broker confirms it, keep the event pending when the publish fails, and never publish an event whose transaction rolled back.

Implements: NFR-REL-02, NFR-COM-05, FR-NET-06, FR-DIS-06

#### Scenario: Committed change reaches the broker

- **GIVEN** core has committed a change together with its `core.disruption.registered` event in the outbox
- **WHEN** the outbox is published
- **THEN** the event is delivered to `notification.core-events.v1`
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

#### Scenario: Restart after the confirm and before the event is marked published

- **GIVEN** the broker confirmed an event
- **WHEN** core's publishing process stops before it records the event as published
- **THEN** on restart it publishes the event again with the same `event_id`
- **AND** each consumer applies its effect once.

#### Scenario: Events published in occurred_at order across the change of clocks

- **GIVEN** two pending events with `occurred_at` `2026-10-25T01:30:00+01:00` (00:30Z) and
  `2026-10-25T01:10:00+00:00` (01:10Z)
- **WHEN** the outbox is published
- **THEN** the 00:30Z event is published first, although its local clock time is later.

### Requirement: Core API independent of event publishing

Core's API SHALL keep serving requests, and SHALL keep writing events to its outbox, while the broker or core's publishing process is down.

Implements: NFR-AVL-02, NFR-REL-02

#### Scenario: Core API while the broker is down

- **GIVEN** the broker or core's publishing process is down
- **WHEN** a passenger consults trips and staff creates a stop
- **THEN** both requests succeed
- **AND** the stop's `core.stop.created` event waits in the outbox.

### Requirement: Bounded retries when publishing the outbox

Core's outbox publishing SHALL wait at most 2 s per broker connection attempt, and SHALL treat a publish as failed when the broker nacks or returns the event, keeps it blocked for 30 s, or loses the connection before the confirm. It SHALL retry a failed publish after 1, 2, 4 and 8 s, then exit with a non-zero status, leaving every unpublished event pending, so that the container restarts it.

Implements: NFR-COM-05, NFR-AVL-04

#### Scenario: Broker recovers during the backoff

- **GIVEN** a pending event and a broker that refuses the first two connection attempts
- **WHEN** core publishes the outbox
- **THEN** it retries after 1 and 2 s and publishes the event on the third attempt.

#### Scenario: Broker stays unavailable

- **GIVEN** a pending event and a broker that refuses every connection
- **WHEN** core publishes the outbox
- **THEN** it retries after 1, 2, 4 and 8 s, then exits with a non-zero status
- **AND** the event is still pending.

#### Scenario: Broker blocks publishing or drops the connection before the confirm

- **GIVEN** a pending event
- **WHEN** the broker keeps publishing blocked for 30 s, or the connection is lost while core waits for the
  confirm
- **THEN** the publish fails, the event stays pending, and core retries it on a new connection after the
  backoff.

### Requirement: Consumer retry routing

RabbitMQ declarative broker definitions SHALL return a message that expires in a consumer's retry queue to that consumer's primary queue only, never through the core exchange. A message SHALL wait in a retry queue for its own delay, and never longer than 8 s.

Implements: NFR-COM-05, NFR-COM-02, NFR-DEP-03

#### Scenario: Retried event returns only to its consumer

- **GIVEN** a `core.trip.cancelled` event, which is routed to both consumers
- **WHEN** notification puts it in its retry queue with a delay of 1 s
- **THEN** after the delay it is back in `notification.core-events.v1`
- **AND** `ticketing.core-events.v1` does not receive another copy.

#### Scenario: Message without its own delay

- **WHEN** a message without an expiration reaches a consumer's retry queue
- **THEN** it returns to that consumer's primary queue within 8 s.

#### Scenario: Broker restarts while messages wait in a retry queue

- **GIVEN** a persistent message waiting in a retry queue and a retained named volume
- **WHEN** RabbitMQ restarts
- **THEN** the message is still delivered to the consumer's primary queue after its delay.

### Requirement: End-to-end event delivery guarantee

Core events SHALL be delivered to each consumer at least once and possibly out of order. Every consumer SHALL acknowledge an event only after its outcome is committed, SHALL apply an event with an already processed `event_id` no second time, and SHALL ignore a change older than the newest one it holds for the same resource. The guarantee and its sources of duplicates and reordering SHALL be documented for consumer authors.

Implements: NFR-COM-06, NFR-REL-06, NFR-REL-02

#### Scenario: Event survives every hand-off

- **GIVEN** a committed change with its event in core's outbox
- **WHEN** the event is published, confirmed, queued and consumed by notification, and the broker restarts
  while the event waits in the queue
- **THEN** notification commits the event's outcome and acknowledges it exactly once.

#### Scenario: Duplicate published after a publisher restart

- **WHEN** the same event reaches a consumer twice because core published it again
- **THEN** the consumer applies it once and acknowledges both deliveries.

#### Scenario: Retry reorders two changes to the same trip

- **GIVEN** `core.trip.delayed` at 10:00Z for a trip fails once and is retried
- **WHEN** `core.trip.cancelled` at 10:05Z for the same trip is processed before the retried event
- **THEN** the retried delayed event is recorded as stale and has no other effect.

## MODIFIED Requirements

### Requirement: Per-consumer event routing

RabbitMQ declarative broker definitions SHALL bind each consumer queue only to the event types listed in `contracts/events/`: trip events to ticketing; disruption events, trip events other than `core.trip.scheduled`, stop, line and schedule events and `core.account.deleted` to notification. Core SHALL publish persistent events with `mandatory=True` and publisher confirms without declaring topology at runtime. Each message SHALL carry the event's `event_id` as its message id and its `correlation_id`.

Implements: NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-COM-06, NFR-OBS-03

#### Scenario: Scheduled trip goes to ticketing only

- **WHEN** core publishes `core.trip.scheduled`
- **THEN** it is delivered to `ticketing.core-events.v1`
- **AND** it is not delivered to `notification.core-events.v1`.

#### Scenario: Trip change goes to both consumers

- **WHEN** core publishes `core.trip.cancelled`
- **THEN** it is delivered to both `ticketing.core-events.v1` and `notification.core-events.v1`.

#### Scenario: Disruption goes to notification only

- **WHEN** core publishes `core.disruption.registered`
- **THEN** it is delivered to `notification.core-events.v1`
- **AND** it is not delivered to `ticketing.core-events.v1`.

#### Scenario: Consumer down while core publishes

- **GIVEN** the notification consumer is stopped
- **WHEN** core publishes `core.disruption.registered`
- **THEN** the event waits in the durable notification queue
- **AND** it is delivered once the consumer is running again.

#### Scenario: Catch-all binding left from an earlier release

- **GIVEN** a consumer queue from an earlier release that still has a stale catch-all `#` binding
- **WHEN** the stale `#` binding is removed and RabbitMQ loads its declarative definitions
- **THEN** the queue receives only its listed event types
- **AND** reloading the declarative definitions changes nothing.

#### Scenario: Unroutable event fails publish when mandatory is enabled

- **GIVEN** an event whose routing key has no bound queue on `core.events.v1`
- **WHEN** core publishes the event with `mandatory=True`
- **THEN** the broker returns the unroutable message and core fails the publish explicitly without silently dropping the event.

#### Scenario: Message carries the event identity

- **WHEN** core publishes an event with `event_id` E and `correlation_id` C
- **THEN** the delivered message is persistent, its message id is E and its correlation id is C.
