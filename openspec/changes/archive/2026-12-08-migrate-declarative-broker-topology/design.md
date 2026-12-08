# Design

## Context

See `proposal.md` (`## Why`) for motivation. Currently, `core/messaging.py` declares exchanges, durable queues, per-event bindings, and dead-letter policies at runtime via AMQP and `RabbitMQManagementApi` (`RABBITMQ_MANAGEMENT_URL`). Moving topology ownership to RabbitMQ's declarative definitions removes runtime Management API coupling from Core while preserving the exact queue names, exchanges, bindings, and dead-letter routing required by `ticketing` and `notification`.

## Goals / Non-Goals

**Goals:**
- Define the complete RabbitMQ topology (`core.events.v1`, `ticketing.*`, `notification.*`, bindings matching `contracts/events/`, and dead-letter policies) in version-controlled declarative files under `infra/rabbitmq/`.
- Simplify `core/messaging.py` (`EventPublisher`) to only serialize, confirm, and publish persistent events with `mandatory=True`.
- Mount the declarative broker configuration in `docker-compose.yml` (and align CI/integration test setups).
- Update `docs/broker-topology.md` and unit/contract/integration tests.

**Non-Goals:**
- Changing queue names, exchange names, event routing rules (`x-consumers`), or consumer retry/DLQ semantics.
- Introducing new message broker technologies or changing `ticketing`/`notification` consumer code.

## Decisions

### TD-001: RabbitMQ owns topology via `definitions.json`, loaded by a one-off step

**Requirements:** NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-DEP-03.

Store the broker topology in `infra/rabbitmq/definitions.json`. `infra/rabbitmq/load-definitions.sh` posts it to the Management API (`POST /api/definitions`) with bounded retries. In `docker-compose.yml` the one-off `rabbitmq-definitions` step runs the script once `rabbitmq` is healthy, and `core` and `notification-worker` start only after it exits with code 0, like the migration steps (ADR-004). CI's `backend-quality-and-tests` job runs the same script against its RabbitMQ service. Keep `definitions.json` synchronized with `contracts/events/*.schema.json` (`x-consumers`) via contract tests in `tests/test_event_routing.py`.

Alternatives considered:
- Keep runtime topology declaration in `core/messaging.py`: rejected because it couples Core application startup/publishing to Management API availability and mixes infrastructure provisioning with application code.
- Import at broker boot (`definitions.local.path` in `rabbitmq.conf`): first chosen, then rejected. When definitions are configured for boot import, RabbitMQ does not create the default user from `RABBITMQ_DEFAULT_USER`/`RABBITMQ_DEFAULT_PASS` (log: `Will not seed default virtual host and user: have definitions to load`). The broker healthcheck never found the user, the `rabbitmq` container stayed unhealthy and the CI deployment job failed. Adding the user to `definitions.json` would commit a credential or its hash, which the project forbids.
- Generate an extra definitions file with the user from the environment in a custom entrypoint: rejected because it keeps the password in a file inside the container and needs JSON escaping in shell, more moving parts than one API call.

### TD-002: Core publishes with `mandatory=True` and publisher confirms without Management API

**Requirements:** NFR-COM-02, NFR-COM-04, NFR-REL-02.

Remove `EventPublisher.declare_topology`, `_remove_catch_all`, `RabbitMQManagementApi`, and `RABBITMQ_MANAGEMENT_URL` from `core/messaging.py`. `EventPublisher.publish` enables publisher confirms (`confirm_delivery`) and calls `basic_publish(..., mandatory=True)` with `delivery_mode=2`. If the broker returns an unroutable message (`Basic.Return`) or fails confirmation, `publish` raises an explicit error so the outbox dispatcher does not mark the event as published.

Alternatives considered:
- Publish with `mandatory=False`: rejected because a missing binding or misconfigured broker would silently drop events instead of failing loudly.
- Keep `RABBITMQ_MANAGEMENT_URL` in Core for read-only verification: rejected because `mandatory=True` + publisher confirms already provide broker-enforced routing verification on every publish without Management API credentials.

### Cross-component interaction summary

- **Core -> RabbitMQ -> Ticketing / Notification**: Asynchronous event delivery over AMQP (`core.events.v1` topic exchange) using `contracts/events/*.schema.json` (NFR-COM-04). Core publishes with publisher confirms and `mandatory=True`; when RabbitMQ is down or returns an unroutable message, `publish` raises an error and the outbox retains the event for retry (NFR-COM-05, NFR-COM-07). Consumers deduplicate on `event_id` and `occurred_at` (NFR-COM-06).

## Risks / Trade-offs

- [Existing RabbitMQ volume has legacy `#` bindings or incompatible queue arguments] → Document manual queue/binding cleanup in `docs/broker-topology.md` and `Migration Plan` below; the definitions import is additive and will not silently delete existing queues.
- [Drift between `contracts/events/` and `infra/rabbitmq/definitions.json`] → Contract test in `tests/test_event_routing.py` asserts `definitions.json` bindings match `contracts/events/` `x-consumers` on every CI run.

## Migration Plan

1. Deploy `infra/rabbitmq/definitions.json` and `infra/rabbitmq/load-definitions.sh` with the `rabbitmq-definitions` step; it runs on every `docker compose up` and is idempotent.
2. If upgrading an existing `rabbitmq-data` volume that still has legacy `#` bindings, remove the stale `#` bindings via Management UI/CLI or recreate the broker volume after draining queues.
3. Rollback: revert the Compose `rabbitmq-definitions` step and restore the previous `core` image if needed. Topology already loaded stays in the `rabbitmq-data` volume.
