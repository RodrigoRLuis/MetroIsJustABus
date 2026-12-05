# Design

## Context

See proposal.md - Why. The existing `EventPublisher` uses the topic exchange `core.events.v1`, declares durable queues `ticketing.core-events.v1` and `notification.core-events.v1`, and binds them with `#`. The local compose topology already has a RabbitMQ management image and the named `rabbitmq-data` volume, but no declarative topology configuration. The event envelope is defined in `contracts/events/core-event-v1.schema.json`.

The change preserves the current versioned exchange and queue names and event envelope. Core remains the only producer; Ticketing and Notification receive separate queue copies. The event path is asynchronous because neither consumer needs to block Core's domain operation.

## Goals / Non-Goals

**Goals:**

- Provision an inspectable, version-controlled RabbitMQ topology with durable, independent queues and consumer-specific retry and dead-letter destinations.
- Keep topology names and event routing compatible with the current publisher and event contract.
- Verify broker routing and persistence with a real RabbitMQ instance and document operational inspection.

**Non-Goals:**

- Change publisher confirms, consumer acknowledgements, retry limits, or consumer processing. These delivery semantics are handled separately; the topology provides their routes.
- Change event payloads, database schemas, service communication paths, or production infrastructure tooling.

## Decisions

### TD-001: Load broker definitions declaratively

**Requirements:** NFR-DEP-03, NFR-REL-02.

Define exchanges, queues, and bindings in a checked-in RabbitMQ definitions file and load it through `definitions.import_backend = local_filesystem` and `definitions.local.path`, mounted read-only by Docker Compose. This is the supported definitions importer and makes the broker topology reproducible alongside the existing compose environment. RabbitMQ does not seed `RABBITMQ_DEFAULT_USER/PASS` when definitions are configured, so `broker/start-with-user.sh` waits for the application to boot, then creates or updates the environment-configured user and its `/` permissions. The broker healthcheck waits for those permissions before dependent services start; no credentials are stored in the definitions file.

Runtime declarations by each producer or consumer were considered but rejected as the source of truth: they duplicate topology ownership across services and make a fresh deployment depend on which process starts first. Manual Management UI setup was rejected because it is not reproducible from the repository.

### TD-002: Preserve the versioned exchange and independent consumer identities

**Requirements:** NFR-COM-02, NFR-COM-03, NFR-COM-04.

Keep `core.events.v1`, `ticketing.core-events.v1`, and `notification.core-events.v1`. Define one durable topic exchange and separate durable queues, each independently bound to receive Core events. Retain the current `#` binding pattern to avoid changing which routing keys the existing publisher can deliver; event names remain governed by the Core event convention and `contracts/events/core-event-v1.schema.json`.

Changing the exchange or queue names to unversioned alternatives was rejected because the running publisher already uses versioned identifiers and the project requires versioned interfaces. A shared queue was rejected because one consumer could then remove messages needed by the other.

### TD-003: Keep retry and dead-letter destinations consumer-specific

**Requirements:** NFR-COM-02, NFR-REL-02.

Provision durable retry and dead-letter destinations for Ticketing and Notification separately. Each consumer's retry exchange and queue are isolated, and each retry queue's dead-letter route targets only that consumer's primary queue. This change sets no queue-level retry TTL: #65 owns retry timing, per-message expiration, acknowledgement policy, bounded attempts, and the decision to mark a delivery terminal. Durable dead-letter messages remain available until explicitly inspected, replayed, or removed; do not silently expire them.

A shared retry or dead-letter destination was rejected because it can couple consumer recovery and make ownership of failed events ambiguous. Broker topology alone cannot guarantee end-to-end delivery from a committed Core transaction; Core's outbox and the publisher-confirm/consumer-acknowledgement behavior remain necessary and are not claimed as completed by this change.

### TD-004: Reuse the named broker volume and keep inspection internal

**Requirements:** NFR-REL-02, NFR-DEP-03.

Continue using the existing `rabbitmq-data` named volume for broker state and mount the declarative files read-only. Keep the Management port unexposed on the host; document inspection through `docker compose exec rabbitmq rabbitmqctl` commands rather than adding a host-accessible management endpoint.

An additional broker volume or exposed management UI was rejected: the current volume already meets the local persistence requirement, and host exposure would add configuration and access risk without being required to inspect exchanges, queues, and bindings.

### TD-005: Verify observable broker behavior against RabbitMQ

**Requirements:** NFR-COM-02, NFR-REL-02, NFR-DEP-03.

Add configuration consistency checks and pytest integration tests that connect to a real RabbitMQ container. Verify that one published persistent event is independently available in both primary queues, that an inactive consumer's queue does not block the other, that consumer-specific retry/dead-letter routes exist and remain isolated, and that a queued event and topology survive a broker restart with the named volume retained. Exercise terminal dead-letter routing using the broker-facing test setup; do not use these tests to define the consumer attempt policy.

Unit-only mocks were rejected for these acceptance cases because they cannot prove RabbitMQ routing, persistence, or dead-letter behavior. Use the existing repository test workflow and compose-managed broker rather than making a broker-independent test appear to satisfy the real-broker criterion.

For the Core-to-RabbitMQ-to-consumer interaction, the existing event schema is the contract; delivery remains asynchronous and at-least-once. Publisher timeouts/confirms and consumer retry/acknowledgement behavior are governed separately. The Core outbox preserves committed changes for publication, and consumers deduplicate by `event_id`; no distributed transaction across Core and the consumers is introduced.

The broker-restart test uses a test-only Compose override that publishes AMQP on loopback only, allowing the host pytest process to restart the dedicated broker project. The default Compose configuration continues to expose no broker or Management ports.

## Risks / Trade-offs

- [Risk] Declarative definitions and publisher configuration can drift. → Keep the existing versioned identifiers and add a consistency test against the broker definitions.
- [Risk] Existing broker volumes may contain older bindings or queues that importing definitions does not remove. → Preserve current exchange/queue names and binding behavior, test both a fresh volume and an existing-volume restart, and do not delete broker state as part of deployment.
- [Risk] A dead-letter queue can grow without bound if failures are not reviewed. → Retain messages rather than silently expiring them, document inspection/replay, and make cleanup an explicit operational action.
- [Risk] Durable broker queues do not alone prove that every committed Core change reaches a consumer. → Keep the outbox and delivery-semantics boundary explicit; do not treat topology tests as proof of publisher confirms or consumer acknowledgement.

## Migration Plan

1. Add the declarative RabbitMQ configuration and mount it into the existing broker service without changing the named volume.
2. Align the Core publisher with the existing versioned exchange and remove runtime ownership of consumer queue declarations once the configured queues are available.
3. Start the compose stack with a fresh volume and verify routing, independent queue copies, dead-letter paths, and broker restart recovery using the real-broker tests.
4. Repeat the topology and restart checks with an existing `rabbitmq-data` volume before deployment; preserve queued messages and do not delete the volume.
5. To roll back, revert the compose mounts and publisher change while retaining the named volume. Leave any new retry/dead-letter queues in place until their messages have been explicitly inspected or cleared; do not remove broker data as an automatic rollback step.

## Open Questions

None. The delivery-policy boundary is intentionally explicit and is not deferred as a design decision.
