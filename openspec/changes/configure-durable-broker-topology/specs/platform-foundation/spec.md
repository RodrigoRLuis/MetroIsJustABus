# Spec Delta

## MODIFIED Requirements

### Requirement: Versioned contracts and allowed communication

Core SHALL publish versioned machine-readable HTTP, event and access-token contracts. Communication SHALL use
only web-to-backend REST, Ticketing-to-Core REST for backfill, and Core events to Ticketing and Notification.
RabbitMQ SHALL route events through a durable versioned topic exchange to independent durable queues with
consumer-specific retry and dead-letter destinations.

Implements: NFR-ARC-04, NFR-ARC-05, NFR-COM-01, NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Approved communication paths

- **WHEN** foundation components exchange requests or events
- **THEN** web uses REST to backend services, Ticketing calls Core over REST only for backfill, and Core publishes events to RabbitMQ for Ticketing and Notification
- **AND** no other component-to-component communication path is used.

#### Scenario: Contract artifacts are available

- **WHEN** a developer checks `contracts/`
- **THEN** `contracts/openapi/core-v1.yaml` describes every core endpoint with its parameters, request body,
  response schemas and error responses
- **AND** each core event type has a JSON Schema for its `data`, used inside the shared event envelope
- **AND** the access-token claims have a JSON Schema
- **AND** contract tests validate every contract document and every example it contains.

#### Scenario: Contract example violates its schema

- **WHEN** an example in a contract document does not validate against the schema it illustrates
- **THEN** the contract tests fail and name the document and the example.

#### Scenario: Implemented endpoints match their contract

- **WHEN** contract tests call the implemented core endpoints
- **THEN** every response body validates against the response schema declared for it in `core-v1.yaml`.

#### Scenario: Trip events and trip endpoints share one schema

- **WHEN** a developer reads the data schema of any `core.trip.*` event type
- **THEN** it is the Trip snapshot schema returned by the trip endpoints, plus an optional `cause_disruption_id`.

#### Scenario: Errors use the shared error shape

- **WHEN** any core endpoint in the contract declares an error response
- **THEN** its body is the shared error schema with `error.code`, `error.message` and `error.correlation_id`.

#### Scenario: Forbidden direct call

- **WHEN** notification needs core-owned information during foundation operation
- **THEN** notification does not call core
- **AND** the design records the event-owned data boundary for later notification capabilities.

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

RabbitMQ SHALL provide a durable topic exchange and separate durable primary, retry, and dead-letter queues for each consumer. Rejected messages SHALL reach only the rejecting consumer's dead-letter queue. The topology and queued events SHALL survive broker restarts when the named volume is retained.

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

- **GIVEN** a queue in the topology already exists with declaration arguments incompatible with Core's declaration
- **WHEN** Core declares the broker topology
- **THEN** Core fails topology initialization with an actionable migration error
- **AND** it leaves the queue and its messages untouched and does not publish events.

#### Scenario: Broker restarts with queued events

- **WHEN** RabbitMQ restarts while persistent events are queued and its named data volume is retained
- **THEN** the exchange, bindings, queued events, retry queues, and dead-letter queues remain available after readiness is restored.

### Requirement: Failed topology initialization prevents event publishing

Core SHALL fail topology initialization when the Management API cannot apply a required policy and SHALL NOT publish events until initialization succeeds.

Implements: NFR-COM-04, NFR-REL-02

#### Scenario: Management API unavailable during topology initialization

- **GIVEN** RabbitMQ's Management API remains unavailable through the configured request attempts
- **WHEN** Core initializes the topology and cannot apply a required dead-letter policy
- **THEN** topology initialization fails with an explicit dependency error
- **AND** Core does not publish the event
- **AND** existing queued messages remain untouched.
