# Design

## Context

The repository currently contains the architecture and requirement catalogue but no broker deployment or event contract files. The approved communication path is `core -> broker -> ticketing, notification`; Core owns event production and its transactional outbox, while Ticketing and Notification own consumer processing and deduplication. The behavioural contract is defined in `specs/event-messaging/spec.md`.

## Goals / Non-Goals

**Goals:**

- Provide one versioned RabbitMQ boundary with isolated durable delivery paths for Ticketing and Notification.
- Make event shape, routing, retry, dead-letter and recovery behaviour explicit and testable.
- Preserve the ownership boundary: the broker transports events but does not own domain state or consumer business logic.
- Support reproducible development deployment and a production-safe configuration surface without committed secrets.

**Non-Goals:**

- Implement Core's transactional outbox or domain event creation.
- Implement Ticketing's trip projection or Notification's matching and delivery.
- Add direct Core-to-consumer calls or any communication path not approved by the architecture.
- Select the wider CI/CD, observability or production deployment platform.

## Decisions

### TD-001: Use a versioned topic exchange with one durable queue per consumer

**Serves:** NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-DEP-01.

RabbitMQ will expose a durable topic exchange named `core.events.v1`. It will route event names such as `core.trip.cancelled` to two durable queues: `ticketing.core.events.v1` and `notification.core.events.v1`. Each queue has its own consumer acknowledgement and dead-letter path, so one consumer being unavailable does not block the other.

A topic exchange is selected over a fanout exchange because routing keys make event ownership and future selective subscriptions explicit. It is selected over a direct exchange because domain event names already form a stable hierarchical namespace. Queue names and routing keys are infrastructure conventions, not domain database identifiers.

The project-wide RabbitMQ decision requires an ADR under `docs/adr/` before implementation is merged. This change's tasks will create that record and keep it consistent with this design.

### TD-002: Treat the event envelope and payload schemas as versioned contracts

**Serves:** NFR-COM-03, NFR-COM-04, NFR-COM-06.

Event contracts will live under `contracts/events/`. A common envelope schema will require `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id` and `data`. Event type schemas will use the naming convention `<component>.<entity>.<past-verb>` and include the declared version in their contract identifier.

The initial contract fixtures will cover the first Core events required by the consumers: trip lifecycle/change events needed by Ticketing's local trip copy and disruption/change events needed by Notification. The Core change owns the final domain payload semantics; this broker change owns the envelope, compatibility rules and registry layout. Optional fields are backward-compatible; incompatible changes require a new `event_version` and coordinated consumer rollout.

### TD-003: Use publisher confirms, consumer acknowledgements and bounded dead-letter retries

**Serves:** NFR-COM-05, NFR-COM-06, NFR-REL-01, NFR-REL-02, NFR-REL-06.

Core publishes asynchronously through the broker using publisher confirms with a 5-second confirmation timeout and at most two idempotent reconnect/publish retries with 100 ms and 500 ms backoff. A failed publish remains pending in Core's outbox; the broker never replaces the outbox.

Consumers acknowledge only after their owning service has durably recorded the event or its deduplication result. Transient consumer failures use three broker-managed redeliveries with 1, 2 and 4 second delays. Exhausted messages move to a consumer-specific dead-letter queue and remain retained for seven days by default, configurable per environment. Duplicate delivery is expected: consumers use `event_id`, and stale domain updates use `occurred_at`.

For the cross-component interactions:

| Interaction | Mode and contract | Timeout/retry | Dependency failure | Duplicate/consistency handling |
|---|---|---|---|---|
| Core -> RabbitMQ | Asynchronous; `contracts/events/envelope.schema.json` plus event schemas | 5 s publisher confirm; 2 retries with bounded backoff | Keep the event pending in Core's outbox and expose broker readiness failure | Outbox identity and `event_id` prevent lost or re-created events |
| RabbitMQ -> Ticketing | Asynchronous; `contracts/events/*.schema.json` | Consumer acknowledgement; 3 bounded redeliveries | Leave the message pending or dead-letter after exhaustion | Ticketing inbox/deduplication uses `event_id`; its implementation is outside this change |
| RabbitMQ -> Notification | Asynchronous; `contracts/events/*.schema.json` | Consumer acknowledgement; 3 bounded redeliveries | Leave the message pending or dead-letter after exhaustion | Notification inbox/deduplication uses `event_id`; its implementation is outside this change |

### TD-004: Persist broker state and expose readiness checks

**Serves:** NFR-AVL-04, NFR-OBS-04, NFR-REL-02, NFR-DEP-03.

Development deployment will run RabbitMQ in its own container with a named persistent volume, durable exchange/queues and non-public network exposure. The broker will expose a readiness check that verifies the node and required topology are usable, not merely that the process is running. Credentials and connection settings come from environment variables; production secrets and TLS settings are injected by deployment and are never committed.

No application database migration is needed because the broker owns only transient transport state. Pending messages are retained until acknowledgement, and dead-letter messages are retained for the configured operational window before expiry. Rollback removes the broker deployment only after consumers are stopped or drained; the volume is preserved so pending messages can be recovered.

## Risks / Trade-offs

- **[Risk]** A dead-letter queue can accumulate messages that no consumer can process. **Mitigation:** bound retention, expose queue depth and readiness metrics, and document replay/quarantine operations.
- **[Risk]** At-least-once delivery means consumers can observe duplicates. **Mitigation:** make `event_id` deduplication part of both consumer contracts and integration tests.
- **[Risk]** A single exchange topology may become too broad as event volume grows. **Mitigation:** keep routing keys versioned and allow additional exchanges only through a recorded ADR.
- **[Risk]** The broker can be available while a required queue or binding is missing. **Mitigation:** readiness checks validate the declared topology and deployment tests publish and consume a canary event.
- **[Risk]** RabbitMQ credentials or management endpoints could be exposed. **Mitigation:** keep the broker on an internal network, avoid publishing management ports by default, and inject credentials through deployment secrets.

## Migration Plan

1. Add the event schemas and topology declaration before any producer or consumer uses them.
2. Deploy RabbitMQ with durable queues, bindings, volume, health/readiness checks and environment configuration.
3. Run broker integration and contract tests with a real RabbitMQ container, including restart and dead-letter scenarios.
4. Roll out Core publisher support and consumer support in separate changes while preserving the versioned exchange and queue names.
5. To roll back, stop publishers and consumers, preserve the broker volume, revert the deployment configuration, and replay pending messages only after the compatible version is restored.
