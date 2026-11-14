# ADR-001: RabbitMQ Event Messaging

- Status: Proposed
- Date: 2026-11-13
- Scope: Message broker infrastructure

## Context

The system has independently deployable Core, Ticketing and Notification components. Core publishes committed changes, while Ticketing and Notification consume those changes without direct coupling. The architecture allows only the path `core -> broker -> ticketing, notification` for these events.

The event boundary must support asynchronous delivery, explicit versioned contracts, duplicate delivery and temporary component failure. The broker must not own business state or replace Core's transactional outbox.

## Decision

Use RabbitMQ as the shared message broker with a durable topic exchange named `core.events.v1`.

The exchange routes event names such as `core.trip.cancelled` to separate durable queues:

- `ticketing.core.events.v1`
- `notification.core.events.v1`

Each consumer queue has its own acknowledgements, retry policy and dead-letter queue. Messages are acknowledged only after the owning consumer has durably recorded the event or its deduplication result. Delivery is at-least-once; consumers identify duplicates with `event_id` and stale updates with `occurred_at`.

Events use versioned JSON Schema contracts under `contracts/events/`. The common envelope contains `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id` and `data`. Incompatible event changes require a new `event_version` and coordinated consumer rollout.

RabbitMQ runs on the internal service network with durable queues and persistent storage. Connection credentials come from environment or deployment secrets and are never committed. Readiness checks verify both broker availability and the required topology.

## Alternatives Considered

### Fanout exchange

Rejected because it broadcasts every event without expressing the event namespace or allowing selective routing as consumers grow.

### Direct exchange

Rejected because the hierarchical event names are better represented by topic matching and future consumers may need selective subscriptions.

### Direct HTTP calls from Core

Rejected because it couples Core availability and request latency to Ticketing and Notification, violating the approved asynchronous communication boundary.

### In-process or database polling

Rejected because it does not provide an independently deployable messaging boundary or durable per-consumer delivery semantics.

## Consequences

Positive consequences:

- Ticketing and Notification can be unavailable without blocking unrelated Core operations.
- Each consumer has isolated backlog, acknowledgement and dead-letter handling.
- Event contracts can evolve through explicit versions.
- Broker restart and consumer recovery can preserve pending messages.

Trade-offs:

- At-least-once delivery requires deduplication in every consumer.
- RabbitMQ adds operational configuration, credentials, monitoring and recovery responsibilities.
- Dead-letter queues require retention and replay/quarantine procedures.

## Requirements

- NFR-COM-02: asynchronous communication
- NFR-COM-03: machine-readable versioned interfaces
- NFR-COM-04: justified communication mechanism
- NFR-COM-06: safe duplicate message handling
- NFR-REL-02: committed events are not lost
- NFR-REL-06: out-of-order delivery tolerance
- NFR-DEP-01: containerized components and supporting services
- NFR-DEP-03: reproducible version-controlled provisioning
