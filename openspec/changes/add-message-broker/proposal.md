# Proposal

## Why

The platform needs a durable asynchronous communication boundary so Core changes can reach Ticketing and Notification without direct coupling. Defining the RabbitMQ boundary, event envelope and failure behaviour now prevents the independently deployable services from inventing incompatible messaging conventions.

Requirements: NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-COM-06 (Must), NFR-REL-02 (Must), NFR-REL-06 (Should), NFR-DEP-01 (Must), NFR-DEP-03 (Must)

## What Changes

- Add the `event-messaging` capability for RabbitMQ-based asynchronous event delivery.
- Define versioned JSON Schema contracts for the shared event envelope and the initial Core event shapes needed by consumers.
- Define durable exchange, consumer queues, routing, retry and dead-letter behaviour for Ticketing and Notification.
- Provide reproducible local configuration, health/readiness validation and persistence across broker restarts.
- Add integration and contract tests for delivery, duplicate messages, out-of-order messages and temporary broker recovery.
- Keep Core outbox implementation, Ticketing/Notification business processing and consumer deduplication in their owning changes.

## Capabilities

### New Capabilities

- `event-messaging`: Versioned, durable and testable asynchronous event transport from Core to Ticketing and Notification through RabbitMQ.

### Modified Capabilities

- None.

## Impact

- **Owning component:** Message broker infrastructure; Core, Ticketing and Notification are affected consumers/producers but retain ownership of their state and processing.
- **Contracts:** New JSON Schema files under `contracts/events/`, including the common event envelope and the initial Core event types; exact event list is finalized in the design.
- **Deployment:** Add the RabbitMQ container, persistent volume, health/readiness checks and environment variables to the development deployment configuration. Production configuration remains environment-specific and must not contain committed secrets.
- **Tests:** Broker integration tests against a real RabbitMQ container, event contract tests, and failure/recovery tests for duplicate delivery, out-of-order delivery, queue persistence and broker restart.
- **Documentation:** Record the topology, routing conventions, retry/dead-letter policy and ownership boundaries in the change design and an ADR because this introduces a project-wide technology boundary.
- **Out of scope:** Core's transactional outbox, producer event creation, Ticketing and Notification handlers, notification matching/delivery, and any new communication path outside `core -> broker -> ticketing, notification`.
