# Design

## Context

The system architecture specifies that Core publishes domain events asynchronously via RabbitMQ to Ticketing and Notification (`core -> broker -> ticketing, notification`). While the platform skeleton contains placeholder configurations and basic in-memory messaging stubs, it lacks a declarative RabbitMQ topology, dead-letter routing, versioned JSON Schema contracts, and automated integration tests against real broker instances.

See `proposal.md` for motivation and requirements traceability.

## Goals / Non-Goals

**Goals:**

- Establish a durable, declarative RabbitMQ topology (`core.events.v1` topic exchange, per-consumer durable queues, and dead-letter queues).
- Provide machine-readable, versioned contracts for the common event envelope and initial Core domain events.
- Implement publisher confirms in Core and manual acknowledgements with dead-letter routing for consumers.
- Ensure consumer fault isolation: failure or lag in Ticketing does not affect Notification, and vice-versa.
- Add an automated pytest test suite for event contract validation and broker integration against real containers.
- Document topology, operational procedures, and rollback in an ADR and runbook.

**Non-Goals:**

- Implement Core's domain event generation logic and outbox background dispatcher worker loop (owned by Core changes).
- Implement Ticketing's trip projection updates or Notification's passenger matching and channel delivery (owned by their respective domain changes).
- Introduce direct REST communication between Notification and Core (prohibited by system architecture).

## Decisions

### TD-001: Declarative topic exchange topology with per-consumer durable queues and DLQs

**Serves:** NFR-COM-02, NFR-COM-04, NFR-DEP-01, NFR-DEP-03.

RabbitMQ will expose a durable topic exchange named `core.events.v1`. Routing keys will follow `<component>.<entity>.<past-verb>` (e.g., `core.trip.cancelled`, `core.disruption.changed`). Events are routed to two durable queues:
- `ticketing.core.events.v1` (bound with `core.#`)
- `notification.core.events.v1` (bound with `core.#`)

Each consumer queue is configured with dead-letter exchange arguments (`x-dead-letter-exchange: core.events.dead`) routing exhausted poison messages to dedicated dead-letter queues:
- `ticketing.core.events.dead`
- `notification.core.events.dead`

The topology is declared declaratively via `infra/rabbitmq/definitions.json` loaded at broker startup, ensuring queues exist before any publisher emits events.

*Alternatives considered:*
- In-code declaration on publish: Rejected because consumer queues would not exist until Core publishes an event, leading to lost events if consumers start first.
- Fanout exchange: Rejected because topic exchanges enable granular routing key filtering for future consumer-specific subscriptions.

### TD-002: Versioned event envelope and payload contracts in JSON Schema

**Serves:** NFR-COM-03, NFR-COM-04, NFR-COM-06.

Contracts are maintained under `contracts/events/`:
- `envelope.schema.json`: Enforces envelope fields `event_id` (UUIDv4), `event_type` (string matching `<component>.<entity>.<past-verb>`), `event_version` (integer >= 1), `occurred_at` (UTC ISO 8601), `producer` (e.g., `core`), `correlation_id` (string/UUID), and `data` (object).
- `core.trip.cancelled.v1.schema.json`: Validates payload for trip cancellation (`trip_id`, `line_id`, `cancelled_at`, `reason`).
- `core.disruption.changed.v1.schema.json`: Validates payload for disruption updates (`disruption_id`, `disruption_type`, `scope`, `time_window`, `description`).

Adding optional fields preserves backward compatibility; breaking payload changes require bumping `event_version`.

*Alternatives considered:*
- Single unconstrained JSON schema: Rejected because it does not guarantee type safety across decoupled services.
- Protocol Buffers: Rejected because JSON over AMQP is the agreed project standard and aligns with human-readable debugging.

### TD-003: Publisher confirms, consumer acknowledgements, and bounded retries

**Serves:** NFR-COM-05, NFR-COM-06, NFR-REL-01, NFR-REL-02, NFR-REL-06.

- **Publisher:** Core publishes using publisher confirms (`delivery_mode=2` persistent messages). Confirmation timeout is 5 seconds with bounded retries (50 ms, 100 ms). If RabbitMQ is unavailable, events remain in Core's `outbox_events` table (`published_at IS NULL`).
- **Consumers:** Consumers acknowledge (`basic_ack`) only after persisting the event identity in the `processed_events` table. If processing encounters an unrecoverable error, the message is rejected (`basic_reject(requeue=False)`) and routed to the dead-letter queue.
- **Idempotency:** Consumers check `processed_events` by `event_id` before invoking business logic. Duplicate deliveries are acknowledged immediately without re-executing domain effects. Stale updates are evaluated using `occurred_at`.

Cross-component interaction details:

| Interaction | Mode and contract | Timeout/retry | Dependency failure | Duplicate/consistency handling |
|---|---|---|---|---|
| Core -> RabbitMQ | Asynchronous; `envelope.schema.json` + domain schemas | 5 s publisher confirm; 2 retries (50 ms, 100 ms) | Outbox row remains pending (`published_at IS NULL`); Core reports degraded broker health | Outbox transaction ensures atomic state+event write; `event_id` prevents duplicate creation |
| RabbitMQ -> Ticketing | Asynchronous; `envelope.schema.json` | Consumer ack; 3 retries (1 s, 2 s, 4 s) | Unacknowledged messages remain queued; exhausted messages routed to `ticketing.core.events.dead` | Ticketing inbox records `event_id` in `processed_events`; duplicate `event_id` acked without effect |
| RabbitMQ -> Notification | Asynchronous; `envelope.schema.json` | Consumer ack; 3 retries (1 s, 2 s, 4 s) | Unacknowledged messages remain queued; exhausted messages routed to `notification.core.events.dead` | Notification inbox records `event_id` in `processed_events`; duplicate `event_id` acked without effect |

### TD-004: Durable broker container deployment and persistent volume

**Serves:** NFR-AVL-04, NFR-OBS-04, NFR-REL-04, NFR-DEP-01, NFR-DEP-03, NFR-SEC-02.

RabbitMQ 4 runs in Docker Compose connected to the internal bridge network `app`. State is persisted in a named volume `rabbitmq-data` mounted at `/var/lib/rabbitmq`.
Environment variables `RABBITMQ_URL`, `RABBITMQ_DEFAULT_USER`, and `RABBITMQ_DEFAULT_PASS` are defined in `.env.example`.
Health checks verify both process status (`rabbitmq-diagnostics -q ping`) and topology availability (`rabbitmqctl list_queues`).

### TD-005: Pytest contract and integration test suite

**Serves:** NFR-TST-01, NFR-TST-02, NFR-TST-04, NFR-TST-06.

Automated verification is structured within the project's standard `pytest` test runner:
- `tests/test_contracts.py`: Contract schema validation tests for envelopes and payloads using `jsonschema`.
- `tests/test_messaging.py`: Real-broker integration tests verifying topic publishing, dual delivery to Ticketing and Notification, consumer failure isolation, and duplicate handling.

## Data Management & Lifecycle

- Broker state is transient transport data; durable messages reside in queues until acknowledged.
- Dead-letter messages in `*.dead` queues are retained for 7 days (operational retention policy per NFR-DAT-01) for inspection, triage, or replay.
- No new database tables are added; Core outbox and consumer inboxes utilize the foundation schemas already defined in `001_foundation.sql`.

## Risks / Trade-offs

- **[Risk] Poison messages accumulating in consumer queues:**
  *Mitigation:* Bounded redeliveries and automatic dead-letter exchange routing isolate failing messages to dead-letter queues without blocking downstream events.
- **[Risk] Duplicate message delivery under network partitions:**
  *Mitigation:* Consumers enforce at-least-once idempotency using the `processed_events` table keyed by `event_id`.
- **[Risk] Secret leakage in configuration:**
  *Mitigation:* No default production passwords committed; development defaults documented only in `.env.example`.

## Migration & Rollback Plan

1. Deploy declarative definitions (`infra/rabbitmq/definitions.json`) and updated RabbitMQ service in `docker-compose.yml`.
2. Verify broker health and topology readiness.
3. Validate contract schemas and run pytest integration tests against the live RabbitMQ container.
4. **Rollback strategy:** If deployment issues occur, stop publishers and consumers, revert Compose definitions, preserve the named volume `rabbitmq-data` to prevent message loss, and restart RabbitMQ.
