# Proposal

## Why

Currently, `core/messaging.py` declares RabbitMQ exchanges, queues, bindings, and dead-letter policies at runtime via AMQP and the Management API (`RabbitMQManagementApi`), which couples Core's publisher startup to broker topology ownership and Management API availability. Migrating the RabbitMQ topology to declarative broker definitions (with Core only publishing persistent events with `mandatory=True`) makes the broker configuration reproducible and version-controlled in infrastructure rather than runtime application code.

Requirements: NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-REL-02 (Must), NFR-DEP-03 (Must)

## What Changes

- **Declarative broker definitions**: Add version-controlled RabbitMQ topology definitions (`infra/rabbitmq/definitions.json`, loaded by `infra/rabbitmq/load-definitions.sh` in a one-off `rabbitmq-definitions` Compose step) declaring the durable `core.events.v1` topic exchange, consumer retry and dead-letter fanout exchanges, durable primary/retry/dead-letter queues for `ticketing` and `notification`, per-event routing-key bindings matching `contracts/events/`, and dead-letter policies.
- **Core publisher simplification (`core/messaging.py`)**: **BREAKING** removal of runtime topology declaration (`EventPublisher.declare_topology`, `RabbitMQManagementApi`, `RABBITMQ_MANAGEMENT_URL` usage, and `_remove_catch_all`). `EventPublisher.publish` publishes persistent messages with `mandatory=True` using publisher confirms (`confirm_delivery`) and fails explicitly if an event cannot be routed.
- **Deployment and CI wiring**: Mount the declarative RabbitMQ configuration and definitions into the `rabbitmq` service in `docker-compose.yml` (and `docker-compose.integration.yml` / `.github/workflows/ci-cd.yml`), and remove the now-unused `RABBITMQ_MANAGEMENT_URL` requirement from Core and `.env.example` (if no longer needed by Core).
- **Documentation and tests**: Update `docs/broker-topology.md` and the unit/contract/integration tests (`tests/test_broker_topology.py`, `tests/test_event_routing.py`, `core/tests/test_messaging.py`, `core/tests/integration/test_event_routing.py`) to reflect declarative broker ownership and `mandatory=True` publishing.

## Capabilities

### New Capabilities

<!-- None -->

### Modified Capabilities

- `platform-foundation`: Shift RabbitMQ topology ownership (exchanges, durable primary/retry/dead-letter queues, per-event bindings, and dead-letter policies) from Core runtime declaration and Management API calls to declarative broker definitions loaded by RabbitMQ, and require Core to publish with `mandatory=True` so unroutable events fail explicitly.

## Impact

- **Owning / affected components**: `infra` (RabbitMQ broker container), `core` (`core/messaging.py`), `ticketing` and `notification` (unchanged consumer queues/bindings, now provisioned declaratively by RabbitMQ).
- **Contracts**: `contracts/events/*.schema.json` (`x-consumers` remains the source of truth verified against declarative bindings by contract tests).
- **Deployment configuration**: `docker-compose.yml`, `docker-compose.integration.yml`, `.github/workflows/ci-cd.yml`, `.env.example`, and new `infra/rabbitmq/` definition/config files.
- **Tests**: `tests/test_broker_topology.py`, `tests/test_event_routing.py`, `core/tests/test_messaging.py`, `core/tests/integration/test_event_routing.py`.
- **Documentation**: `docs/broker-topology.md`, `openspec/specs/platform-foundation/spec.md`.
