# event-messaging Specification Delta

## Purpose
Establishes the durable RabbitMQ exchange and queue topology, versioned event schemas, dead-letter routing, and resilience mechanisms for asynchronous event communication.

## ADDED Requirements

### Requirement: Durable event delivery topology

The system SHALL provide a durable RabbitMQ topic exchange named `core.events.v1` and dedicated durable queues for Ticketing and Notification, ensuring asynchronous event delivery without direct service coupling.

Implements: NFR-COM-02, NFR-COM-04, NFR-DEP-01

#### Scenario: Normal delivery to both consumers

- **WHEN** Core publishes an event to `core.events.v1` with a matching routing key
- **THEN** both `ticketing.core.events.v1` and `notification.core.events.v1` receive the message
- **AND** consumers receive the message independently.

#### Scenario: Consumer queue isolation

- **WHEN** one consumer queue fails or does not acknowledge messages
- **THEN** delivery to the other consumer queue continues without interruption or message loss.

### Requirement: Versioned event contracts

The system SHALL publish and validate machine-readable JSON Schema contracts for a standardized event envelope and domain event types.

Implements: NFR-COM-03, NFR-COM-04

#### Scenario: Valid event passes contract validation

- **WHEN** an event payload adheres to `contracts/events/envelope.schema.json` and its domain event schema
- **THEN** contract validation succeeds
- **AND** the payload includes required fields `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id`, and `data`.

#### Scenario: Invalid event envelope rejection

- **WHEN** an event missing required envelope fields or with invalid types is validated
- **THEN** contract validation fails with schema violation errors.

### Requirement: Resilient delivery and dead-letter handling

The messaging infrastructure SHALL manage message persistence, duplicate tolerance, and routing of unprocessable messages to consumer-specific dead-letter queues.

Implements: NFR-COM-05, NFR-COM-06, NFR-REL-01, NFR-REL-02, NFR-REL-06, NFR-DEP-03

#### Scenario: Poison message routed to dead-letter queue

- **WHEN** a message repeatedly fails consumer processing and is rejected without requeue
- **THEN** RabbitMQ routes the message to the consumer's dedicated dead-letter queue
- **AND** normal queue processing for subsequent messages is not blocked.

#### Scenario: Duplicate event delivery

- **WHEN** an event with a previously processed `event_id` is delivered to a consumer
- **THEN** the consumer acknowledges the duplicate without repeating domain state changes.

#### Scenario: Broker restart persistence

- **WHEN** the RabbitMQ container restarts while unacknowledged messages exist in durable queues
- **THEN** all unacknowledged messages remain available in the queues upon broker recovery.
