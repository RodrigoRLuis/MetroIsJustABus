# Spec Delta

## MODIFIED Requirements

### Requirement: Versioned contracts and allowed communication

The system SHALL publish machine-readable, versioned HTTP and event contracts and SHALL restrict
communication to web-to-backend REST, ticketing-to-core REST backfill, and core-to-RabbitMQ events
consumed by Ticketing and Notification. RabbitMQ SHALL route Core events through a versioned durable
topic exchange to independent durable queues, with consumer-specific retry and dead-letter destinations.

Implements: NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Contract artifacts are available

- **WHEN** a developer checks `contracts/`
- **THEN** versioned OpenAPI documents and JSON Schemas describe the foundation endpoints and event envelope
- **AND** contract tests validate the implemented endpoint and event shapes.

#### Scenario: Forbidden direct call

- **WHEN** notification needs core-owned information during foundation operation
- **THEN** notification does not call core
- **AND** the design records the event-owned data boundary for later notification capabilities.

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

#### Scenario: Broker restarts with queued events

- **WHEN** RabbitMQ restarts while persistent events are queued and its named data volume is retained
- **THEN** the exchange, queue bindings, queued events, retry destinations, and dead-letter destinations remain available after readiness is restored.
