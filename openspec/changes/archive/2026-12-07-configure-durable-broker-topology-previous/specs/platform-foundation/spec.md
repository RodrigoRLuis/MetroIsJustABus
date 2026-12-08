# Spec Delta

## MODIFIED Requirements

### Requirement: Per-consumer event routing

Core SHALL route each core event only to the consumer queues bound to its event type as listed in `contracts/events/`: trip events to ticketing; disruption events, trip events other than `core.trip.scheduled`, stop, line and schedule events and `core.account.deleted` to notification. Core SHALL declare these bindings at runtime and remove any stale catch-all `#` binding idempotently.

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

- **GIVEN** a consumer queue that is still bound to the core exchange with the catch-all routing key `#`
- **WHEN** core declares its broker topology
- **THEN** the catch-all binding is removed and the queue receives only its listed event types
- **AND** declaring the topology again changes nothing.

## ADDED Requirements

### Requirement: Durable broker queues and dead-letter routing

RabbitMQ SHALL maintain a durable topic exchange and separate durable primary, retry, and dead-letter queues for each consumer. A message rejected with requeue disabled SHALL reach that consumer's dead-letter queue without affecting the other consumer. The topology and queued events SHALL survive broker restarts when the named volume is retained.

Implements: NFR-COM-02, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Rejected message reaches its consumer dead-letter queue

- **WHEN** a consumer rejects its delivery with requeue disabled
- **THEN** RabbitMQ routes the message to that consumer's durable dead-letter queue
- **AND** the other consumer's queue and dead-letter queue remain unaffected.

#### Scenario: Existing queue has incompatible declaration arguments

- **GIVEN** a queue in the topology already exists with declaration arguments incompatible with Core's declaration
- **WHEN** Core declares the broker topology
- **THEN** Core fails topology initialization with an actionable migration error
- **AND** it leaves the queue and its messages untouched and does not publish events.

#### Scenario: Broker restarts with queued events

- **WHEN** RabbitMQ restarts while persistent events are queued and its named data volume is retained
- **THEN** the exchange, bindings, queued events, retry queues, and dead-letter queues remain available after readiness is restored.
