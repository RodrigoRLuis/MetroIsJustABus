# Proposal

## Why

The platform requires a durable, versioned asynchronous communication boundary so that Core state changes can reliably reach Ticketing and Notification without direct coupling. Implementing the RabbitMQ topology, event envelope contract, dead-letter routing, and automated integration tests establishes the architectural foundation needed before consumer-specific domain features are implemented.

Requirements: NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-COM-06 (Must), NFR-REL-01 (Must), NFR-REL-02 (Must), NFR-REL-06 (Should), NFR-DEP-01 (Must), NFR-DEP-03 (Must)

## What Changes

- Introduce the `event-messaging` capability for RabbitMQ-based asynchronous event transport.
- Define versioned JSON Schema contracts under `contracts/events/`, including the standard `envelope.schema.json` and initial Core domain event schemas (`core.trip.cancelled.v1`, `core.disruption.changed.v1`).
- Establish a declarative RabbitMQ topology with durable topic exchange `core.events.v1`, durable consumer queues (`ticketing.core.events.v1`, `notification.core.events.v1`), and dedicated consumer dead-letter queues (`*.dead`) with dead-letter exchange routing.
- Configure durable broker deployment with a named volume (`rabbitmq-data`), health and topology readiness checks, and externalized environment variables without committed secrets.
- Add automated pytest contract and integration tests covering real RabbitMQ publishing, dual-queue delivery, duplicate message tolerance, consumer queue isolation, and broker restart recovery.
- Record the architectural decision in `docs/adr/003-rabbitmq-event-messaging.md` and operational guide in `docs/message-broker.md`.

## Capabilities

### New Capabilities

- `event-messaging`: Versioned, durable, and testable asynchronous event transport from Core to Ticketing and Notification through RabbitMQ.

### Modified Capabilities

- None.

## Impact

- **Owning component:** Message broker infrastructure; Core is the event publisher, and Ticketing and Notification are event consumers.
- **Contracts:** Creates `contracts/events/envelope.schema.json`, `contracts/events/core.trip.cancelled.v1.schema.json`, and `contracts/events/core.disruption.changed.v1.schema.json`.
- **Deployment:** Configures RabbitMQ container in `docker-compose.yml` with declarative definitions, persistent volume `rabbitmq-data`, health/readiness checks, and `.env.example` settings.
- **Tests:** Adds automated pytest contract tests and integration tests running against real RabbitMQ verifying delivery, failure handling, queue isolation, and container restart.
- **Documentation:** Adds ADR `docs/adr/003-rabbitmq-event-messaging.md` and operational runbook `docs/message-broker.md`.
- **Out of scope:** Core's internal domain event generation and transactional outbox persistence, Ticketing's local trip read model updates, and Notification's passenger matching or delivery logic.
