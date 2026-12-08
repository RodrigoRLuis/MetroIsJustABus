# Proposal

## Why

Currently, `core/messaging.py` declares RabbitMQ exchanges, queues, bindings, and dead-letter policies at runtime via AMQP and the Management API (`RabbitMQManagementApi`), which couples Core's publisher startup to broker topology ownership and Management API availability. Migrating the RabbitMQ topology to declarative broker definitions (with Core only publishing persistent events with `mandatory=True`) makes the broker configuration reproducible and version-controlled in infrastructure rather than runtime application code.

Requirements: NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-REL-02 (Must), NFR-DEP-03 (Must)

## What Changes

- **Declarative broker definitions**: Add version-controlled RabbitMQ topology definitions (`infra/rabbitmq/definitions.json`, loaded by `infra/rabbitmq/load-definitions.sh` in a one-off `rabbitmq-definitions` Compose step) declaring the durable `core.events.v1` topic exchange, consumer retry and dead-letter fanout exchanges, durable primary/retry/dead-letter queues for `ticketing` and `notification`, per-event routing-key bindings matching `contracts/events/`, and dead-letter policies.
- **Core publisher simplification (`core/messaging.py`)**: **BREAKING** removal of runtime topology declaration (`EventPublisher.declare_topology`, `RabbitMQManagementApi`, `RABBITMQ_MANAGEMENT_URL` usage, and `_remove_catch_all`). `EventPublisher.publish` publishes persistent messages with `mandatory=True` using publisher confirms (`confirm_delivery`) and fails explicitly if an event cannot be routed.
- **Deployment and CI wiring**: Add the one-off `rabbitmq-definitions` step to `docker-compose.yml`, which runs `infra/rabbitmq/load-definitions.sh` against the Management API once `rabbitmq` is healthy; `core` and `notification-worker` start only after it succeeds. The `rabbitmq` service itself mounts no definitions, because importing them at boot stops RabbitMQ from creating the user from the environment. CI (`.github/workflows/ci-cd.yml`) and `make test-integration` (`Makefile`) run the same script. Core no longer reads `RABBITMQ_MANAGEMENT_URL`; `.env.example` keeps it for the loader step and the tests.
- **Documentation and tests**: Update `docs/broker-topology.md` and the unit/contract/integration tests (`tests/test_broker_topology.py`, `tests/test_event_routing.py`, `tests/test_notification_deployment.py`, `core/tests/test_messaging.py`, `core/tests/integration/test_event_routing.py`, `tests/integration/test_core_to_notification_events.py`) to reflect declarative broker ownership and `mandatory=True` publishing.

## Capabilities

### New Capabilities

<!-- None -->

### Modified Capabilities

- `platform-foundation`: Shift RabbitMQ topology ownership (exchanges, durable primary/retry/dead-letter queues, per-event bindings, and dead-letter policies) from Core runtime declaration and Management API calls to declarative broker definitions loaded by RabbitMQ, and require Core to publish with `mandatory=True` so unroutable events fail explicitly.

## Impact

- **Owning / affected components**: `infra` (RabbitMQ broker container), `core` (`core/messaging.py`), `ticketing` and `notification` (unchanged consumer queues/bindings, now provisioned declaratively by RabbitMQ).
- **Contracts**: `contracts/events/*.schema.json` (`x-consumers` remains the source of truth verified against declarative bindings by contract tests).
- **Deployment configuration**: `docker-compose.yml` (new `rabbitmq-definitions` step), `.github/workflows/ci-cd.yml`, `Makefile` (`test-integration`), and new `infra/rabbitmq/definitions.json` and `infra/rabbitmq/load-definitions.sh`. `docker-compose.integration.yml` and `.env.example` are unchanged.
- **Tests**: `tests/test_broker_topology.py`, `tests/test_event_routing.py`, `tests/test_notification_deployment.py`, `core/tests/test_messaging.py`, `core/tests/integration/test_event_routing.py`, `tests/integration/test_core_to_notification_events.py`.
- **Documentation**: `docs/broker-topology.md`, `openspec/specs/platform-foundation/spec.md`.
