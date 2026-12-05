# platform-foundation Specification

## Purpose
Establishes the initial runnable architecture, shared component layout, containers, persistence, and communication foundation.

## Requirements

### Requirement: Independently runnable components

The system SHALL provide independently buildable and runnable web, core, ticketing, and notification
components, each with its own source manifest, configuration, container image, and `GET /health` and
`GET /version` endpoints.

Implements: NFR-ARC-01, NFR-ARC-02, NFR-ARC-03, NFR-OBS-04, NFR-OBS-06, NFR-DEP-01

#### Scenario: All components start locally

- **WHEN** the development compose topology is started with the documented environment
- **THEN** all four application containers become ready and each health endpoint reports readiness
- **AND** each version endpoint reports the application version and source commit.

#### Scenario: One component is unavailable

- **WHEN** notification is stopped after the other components are healthy
- **THEN** core, ticketing, and web health endpoints remain independently reachable
- **AND** the compose topology reports notification as unavailable without masking unrelated services.

### Requirement: Owned persistence

Each backend component SHALL use only its own PostgreSQL database, with versioned migrations,
durable development storage, transaction support, and no cross-component database access.

Implements: NFR-ARC-04, NFR-REL-04, NFR-DEP-03

#### Scenario: Databases are isolated

- **WHEN** the local topology is inspected and each service runs its migration command
- **THEN** core, ticketing, and notification connect to distinct database names and credentials
- **AND** no service is configured with another service's database URL.

#### Scenario: Database container restarts

- **WHEN** a database container is restarted without deleting its named volume
- **THEN** its migrated foundation data remains available after readiness is restored.

### Requirement: Versioned contracts and allowed communication

The system SHALL publish versioned machine-readable HTTP and event contracts. RabbitMQ SHALL route
Core events through a durable, versioned topic exchange to independent durable queues with
consumer-specific retry and dead-letter destinations.

Implements: NFR-ARC-04, NFR-ARC-05, NFR-COM-01, NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Approved communication paths

- **WHEN** foundation components exchange requests or events
- **THEN** web uses REST to backend services, Ticketing calls Core over REST only for backfill, and Core publishes events to RabbitMQ for Ticketing and Notification
- **AND** no other component-to-component communication path is used.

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

### Requirement: Resilient remote communication

Every foundation remote call SHALL have a timeout, bounded retries with backoff where safe,
correlation ID propagation, and an explicit dependency-down outcome; effectful operations SHALL
support idempotency keys and duplicate handling.

Implements: NFR-COM-05, NFR-COM-06, NFR-COM-07, NFR-REL-02

#### Scenario: Core is unavailable during ticketing backfill

- **WHEN** ticketing requests a missing trip read-model record and core times out
- **THEN** ticketing stops after the configured bounded retry policy
- **AND** returns a defined dependency-unavailable result without creating partial data.

#### Scenario: Duplicate event delivery

- **WHEN** ticketing or notification receives the same event more than once
- **THEN** the consumer records or applies it at most once using a durable event identity
- **AND** acknowledges the duplicate without creating duplicate domain effects.

#### Scenario: Committed core change

- **WHEN** core commits a state change that produces an event
- **THEN** the state change and outbox row commit atomically
- **AND** a publisher can retry delivery after broker or process failure without losing the event.

### Requirement: Foundation observability and configuration

Every component SHALL read runtime configuration from environment variables, emit structured JSON
logs with a correlation ID, and expose versioned health information without logging secrets,
tokens, passwords, or personal data.

Implements: NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-OBS-06, NFR-SEC-02

#### Scenario: Correlation ID propagation

- **WHEN** a request includes `X-Correlation-Id`
- **THEN** the receiving service includes the same ID in structured logs and downstream REST or event metadata
- **AND** creates an ID at the edge when the header is absent.

#### Scenario: Missing required configuration

- **WHEN** a service starts without a required non-secret configuration value
- **THEN** startup fails with an actionable configuration error
- **AND** the service does not silently use a production-like default.

### Requirement: Automated foundation verification

The repository SHALL provide automated unit, real-dependency integration, contract, and startup smoke
tests for the foundation and shall run static quality checks for every component.

Implements: NFR-TST-01, NFR-TST-02, NFR-TST-04, NFR-TST-05, NFR-TST-06, NFR-TST-09

#### Scenario: Fresh checkout verification

- **WHEN** the documented validation command is run from a fresh checkout with supported dependencies
- **THEN** all foundation tests and quality checks run without relying on host-installed databases or brokers
- **AND** failures identify the component and check that failed.

#### Scenario: Restart and retry verification

- **WHEN** an integration test stops a dependency, delivers a duplicate message, or repeats an idempotent request
- **THEN** the test verifies the documented recovery, bounded retry, or duplicate-safe outcome.
