# event-messaging Specification

## Purpose

Provides a shared asynchronous event transport so Core can publish committed changes to Ticketing and Notification without direct service coupling. The capability defines durable delivery, versioned event contracts and recovery behaviour for the RabbitMQ boundary.

## Requirements

### Requirement: Events are delivered through durable consumer paths
The system SHALL provide RabbitMQ-based asynchronous delivery from Core to separate durable consumer paths for Ticketing and Notification.
Implements: NFR-COM-02, NFR-DEP-01, NFR-DEP-03

#### Scenario: Event reaches both consumers
- **WHEN** Core publishes a valid event to the configured event exchange
- **THEN** the event is routed to the durable Ticketing and Notification consumer paths without Core calling either consumer directly

#### Scenario: Consumer is temporarily unavailable
- **WHEN** a consumer is disconnected while Core publishes an event
- **THEN** the event remains available on that consumer's durable path until the consumer reconnects or the retry policy moves it to the dead-letter path

### Requirement: Events use a versioned machine-readable contract
The system SHALL validate exchanged events against versioned JSON Schema contracts with the required event envelope and an explicit event type and version.
Implements: NFR-COM-03, NFR-COM-04

#### Scenario: Valid event is accepted
- **WHEN** an event contains `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id` and `data` with a supported schema version
- **THEN** the broker boundary accepts it for routing and preserves its envelope and payload unchanged

#### Scenario: Invalid event is rejected
- **WHEN** an event is missing a required envelope field or does not match its declared versioned schema
- **THEN** the event is rejected before consumer processing and the failure is observable for operational diagnosis

### Requirement: Delivery tolerates duplicates and reordering
The event transport SHALL provide at-least-once delivery and consumers SHALL be able to identify duplicate events by `event_id` and stale updates by `occurred_at`.
Implements: NFR-COM-06, NFR-REL-01, NFR-REL-06

#### Scenario: Event is redelivered
- **WHEN** the broker redelivers an event after an acknowledgement failure
- **THEN** the consumer can recognize the repeated `event_id` and does not apply the same event effect twice

#### Scenario: Events arrive out of order
- **WHEN** two events for the same domain object arrive with an older `occurred_at` after a newer event
- **THEN** the consumer can identify the stale event and does not replace newer state with it

### Requirement: Broker recovery preserves pending events
The broker deployment SHALL expose readiness health and persist durable messaging state so pending events survive a broker restart and delivery resumes after recovery.
Implements: NFR-AVL-04, NFR-OBS-04, NFR-REL-02

#### Scenario: Broker restarts with pending events
- **WHEN** RabbitMQ restarts while a durable queue contains an unacknowledged or pending event
- **THEN** the event remains available after recovery and can be delivered without being silently lost

#### Scenario: Broker is not ready
- **WHEN** RabbitMQ is unavailable or not ready
- **THEN** its readiness check reports failure and dependent components can apply their defined failure and retry behaviour instead of treating the broker as healthy
