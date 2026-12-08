# Spec Delta

## MODIFIED Requirements

### Requirement: Per-consumer event routing

RabbitMQ declarative broker definitions SHALL bind each consumer queue only to the event types listed in `contracts/events/`: trip events to ticketing; disruption events, trip events other than `core.trip.scheduled`, stop, line and schedule events and `core.account.deleted` to notification. Core SHALL publish persistent events with `mandatory=True` and publisher confirms without declaring topology at runtime.

Implements: NFR-COM-02, NFR-COM-03, NFR-COM-04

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

### Requirement: Durable broker queues and dead-letter routing

RabbitMQ declarative broker definitions SHALL provide a durable topic exchange, consumer retry and dead-letter exchanges, separate durable primary, retry, and dead-letter queues for each consumer, and dead-letter policies. Rejected messages SHALL reach only the rejecting consumer's dead-letter queue. The topology and queued events SHALL survive broker restarts when the named volume is retained.

Implements: NFR-COM-02, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Core event reaches independent consumer queues

- **WHEN** Core publishes a persistent event using the versioned exchange and Core event routing-key convention
- **THEN** RabbitMQ routes a copy to each consumer's separate durable queue
- **AND** each queue is bound independently so one consumer's state does not consume or remove the other's copy.

#### Scenario: One consumer is slow or unavailable

- **WHEN** Ticketing or Notification is not consuming events
- **THEN** its event remains in its own durable queue
- **AND** the other consumer continues receiving its independently routed copy.

#### Scenario: Consumer-specific dead-letter routing

- **WHEN** a consumer's delivery policy sends a terminally failed event to its dead-letter destination
- **THEN** RabbitMQ retains it in that consumer's durable dead-letter queue
- **AND** the other consumer's queue and dead-letter destination are unaffected.

#### Scenario: Rejected message reaches its consumer dead-letter queue

- **WHEN** a consumer rejects its delivery with requeue disabled
- **THEN** RabbitMQ routes the message to that consumer's durable dead-letter queue
- **AND** the other consumer's queue and dead-letter queue remain unaffected.

#### Scenario: Existing queue has incompatible declaration arguments

- **GIVEN** a queue in the topology already exists with declaration arguments incompatible with RabbitMQ's declarative definitions
- **WHEN** the declarative definitions are loaded on deployment
- **THEN** RabbitMQ leaves the existing queue and its messages untouched without silently altering or deleting them.

#### Scenario: Broker restarts with queued events

- **WHEN** RabbitMQ restarts while persistent events are queued and its named data volume is retained
- **THEN** the exchange, bindings, queued events, retry queues, and dead-letter queues remain available after readiness is restored.

## REMOVED Requirements

### Requirement: Failed topology initialization prevents event publishing

**Reason**: Core no longer declares RabbitMQ exchanges, queues, bindings, or dead-letter policies at runtime or calls the RabbitMQ Management API; topology is owned declaratively by RabbitMQ definitions.
**Migration**: Remove `EventPublisher.declare_topology`, `RabbitMQManagementApi`, and `RABBITMQ_MANAGEMENT_URL` from Core; load `infra/rabbitmq/definitions.json` into RabbitMQ through the one-off `rabbitmq-definitions` step and publish from Core with `mandatory=True`.
