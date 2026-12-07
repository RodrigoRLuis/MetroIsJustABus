# Design

## Context

See proposal.md - Why. The current `main` branch already gives Core runtime ownership of the RabbitMQ exchange, per-consumer queues, and event-type bindings. TD-013 and the `Per-consumer event routing` requirement define the routing keys in `contracts/events/` and require stale catch-all `#` bindings to be removed. Existing queue declarations have no dead-letter arguments, and deployed named volumes may contain those queues.

The local RabbitMQ image includes the Management plugin. CI provides a RabbitMQ service, the root `conftest.py` exposes the `rabbitmq_url` fixture, and `CI=true` makes a missing test URL fail instead of silently skipping integration tests.

## Goals / Non-Goals

**Goals:**

- Keep Core as the single runtime owner of broker topology and align it with TD-013.
- Preserve durable, independent consumer queues and provide consumer-specific retry and dead-letter destinations.
- Route a non-requeued rejection to the rejecting consumer's DLQ without redeclaring existing queues with inequivalent arguments.
- Run routing and rejection tests against the CI RabbitMQ service; keep the broker-restart test opt-in.

**Non-Goals:**

- Configure automatic retry, backoff, per-message expiration, retry limits, publisher confirms, or consumer acknowledgement policy; #65 owns delivery semantics.
- Change event payloads, add communication paths, or change application database schemas.

## Decisions

### TD-001: Core owns runtime topology declarations

**Requirements:** NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-DEP-03.

Core declares the exchange, durable queues, bindings, and dead-letter policies when it initializes its publisher. The declarations are idempotent and complete before Core publishes events. Remove the competing definitions import and user-provisioning path; Compose continues to configure the broker user through `RABBITMQ_PASSWORD`.

Runtime Core ownership was chosen to match the current `main` implementation and avoid two sources of truth. Broker-imported definitions and consumer-owned declarations were rejected because they would conflict with Core's runtime declarations or duplicate topology ownership.

### TD-002: Bind only contract-assigned event types

**Requirements:** NFR-COM-02, NFR-COM-03, NFR-COM-04.

Core uses the event-type routing metadata in `contracts/events/` to bind each consumer queue only to its assigned event types. Keep the existing exchange and queue names. During each idempotent declaration, remove any stale `#` binding before applying the contract-specific bindings.

This follows TD-013 and avoids schedule events being queued for Notification. The catch-all `#` binding is rejected because it violates the per-consumer contract and can delay relevant notification events.

### TD-003: Apply consumer-specific dead-letter policies

**Requirements:** NFR-COM-02, NFR-COM-04, NFR-REL-02, NFR-DEP-03.

Declare a durable dead-letter exchange and queue for each consumer and bind each exchange only to its own DLQ. Configure each primary queue's `dead-letter-exchange` using a separate RabbitMQ Management API policy. Policies do not change the queue's declaration arguments, so Core can continue declaring existing queues without arguments and avoid `PRECONDITION_FAILED` on volumes created by the current `main` branch.

A delivery rejected with `requeue=False` is routed by RabbitMQ to the matching consumer's DLQ. Keep durable retry queues isolated per consumer, but do not configure an automatic retry cycle, TTL, or backoff in this change; #65 will define those semantics. Directly publishing a test message to the DLX is not evidence that rejection routing works and is not an acceptable test.

The policy update is an idempotent synchronous `PUT` to the internal Management API, using `RABBITMQ_MANAGEMENT_URL` and the configured RabbitMQ credentials. Use a five-second request timeout and at most three attempts with bounded backoff. If the policy cannot be applied, topology initialization fails with an explicit error and the publisher must not publish the event. Test the request failure and bounded retry behavior with a stubbed `urlopen` and an injected sleep function; tests must not sleep or use real clocks.

This change does not claim that Core readiness changes when policy setup fails: `EventPublisher` initializes topology lazily during `publish`, and the Core app does not currently initialize it as a readiness dependency. Defer the readiness gate to #54, `Core Backend: Domain Events and Outbox Publishing`. That issue must require the dispatcher to report ready only after topology and policy setup succeeds, and to leave an outbox event pending when publishing fails. Wiring the dispatcher or readiness behavior into this change was rejected because it belongs to #54's outbox lifecycle.

Queue declaration arguments were rejected because changing an existing durable queue's arguments causes an inequivalent-argument failure. Direct publishing to the DLQ was rejected because it bypasses RabbitMQ's rejection and dead-letter behavior.

### TD-004: Preserve broker state and keep management internal

**Requirements:** NFR-REL-02, NFR-DEP-03.

Retain the `rabbitmq-data` named volume. Configure `RABBITMQ_PASSWORD` consistently in `.env.example`, Compose, and `RABBITMQ_URL`; configure `RABBITMQ_MANAGEMENT_URL` for Core's internal policy updates and require `RABBITMQ_DEFAULT_USER` in Compose. Do not publish the Management API port to the host. Policies and topology declarations must be repeatable against an existing volume without deleting queues or messages.

To roll back, keep the queues, exchanges, policies, and named volume until queued and dead-lettered messages have been reviewed. Remove a policy only as an explicit operational action; never delete the volume as part of rollback.

### TD-005: Verify runtime routing and rejection in CI

**Requirements:** NFR-COM-02, NFR-REL-02, NFR-DEP-03.

Use the existing `rabbitmq_url` fixture and mark the real-broker routing and DLQ tests with `integration`. The CI RabbitMQ service must use an image with the Management plugin enabled, and CI must execute these tests without an environment-based skip. Core's runtime declarations and policies initialize the broker; CI does not import `broker/definitions.json`.

The DLQ test publishes through the primary exchange to the primary consumer queue, consumes the delivery, rejects it with `requeue=False`, and verifies that the same message appears in that consumer's DLQ while the other consumer's queues remain unaffected. The test must not publish directly to the DLX. The broker-restart test alone requires the explicit `RABBITMQ_TEST_COMPOSE_PROJECT` opt-in and uses the dedicated Compose project and retained named volume.

Core-to-consumer events remain asynchronous AMQP messages described by the existing event schemas. The Core outbox is the consistency mechanism for committed events; consumers deduplicate by `event_id`. No distributed transaction is introduced. The Management API policy update is a synchronous control-plane call with a timeout and bounded retries. Until #54 wires the outbox dispatcher into Core readiness, this change only guarantees that a topology initialization error prevents the attempted event from being published.

## Risks / Trade-offs

- [Risk] Core requires Management API credentials to configure policies → Keep the endpoint on the internal Compose network, use the existing configured broker credentials, and never expose the Management port to the host.
- [Risk] The current Core health endpoint does not depend on lazy publisher initialization → Defer the readiness gate to #54 and make that issue's acceptance criteria explicit; in this change, a failed topology initialization prevents the attempted event from being published.
- [Risk] A dead-letter queue can grow without bound → Document inspection and explicit cleanup; do not silently expire messages.
- [Risk] Retry queues are provisioned but automatic retries are not configured → State clearly that retry timing, expiration, and limits belong to #65.
- [Risk] Existing volumes may contain stale bindings or policies → Remove stale `#` bindings idempotently and replace named DLX policies without deleting queues or persisted messages.

## Migration Plan

1. Rebase onto the current `main` and align runtime declarations with TD-013 and the event routing metadata.
2. Remove the definitions import and startup script; require `RABBITMQ_DEFAULT_USER`, `RABBITMQ_PASSWORD`, and `RABBITMQ_MANAGEMENT_URL` in Compose and list them in `.env.example`.
3. Keep queue declarations argument-compatible with existing queues; install the per-consumer DLX policies and declare durable exchanges and destination queues.
4. Change the CI RabbitMQ image to the Management variant and run routing/rejection tests using `rabbitmq_url`; keep restart persistence testing opt-in.
5. Before merging, have the authorized VM operator add `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL` to `/opt/metroisjustabus/.env`; do not commit production values. Verify Compose configuration on the VM without exposing the values in logs or PR evidence.
6. To roll back, retain the named volume, queues, and policies until messages have been reviewed. Remove policies only through an explicit rollback step after confirming that no consumer relies on dead-letter routing.

## Open Questions

None. Runtime ownership, event-specific bindings, the basic rejection-to-DLQ test, and deferral of retry backoff to #65 were confirmed by the user.
