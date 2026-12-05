# Proposal

## Why

Core events need a durable RabbitMQ topology with independent delivery paths for Ticketing and Notification. The current publisher declares its exchange and queues at runtime, while the compose broker only persists broker state; the topology, its restart behavior, and its real-broker verification are not yet defined together.

Requirements: NFR-COM-02 (Must), NFR-REL-02 (Must), NFR-DEP-03 (Must)

## What Changes

- Define the core topic exchange, separate durable consumer queues and bindings, plus per-consumer retry and dead-letter destinations as version-controlled broker configuration.
- Persist broker state in the existing named `rabbitmq-data` volume and ensure configured topology is available after broker restarts.
- Keep topology names aligned with the existing versioned publisher and event contract; do not change the event envelope or introduce new service communication paths.
- Verify routing, consumer isolation, configured retry/dead-letter destinations, and persistence against a real RabbitMQ broker; document how to inspect the topology.
- Keep publisher confirms, consumer acknowledgements, and retry timing and bounds outside this change; #65 will configure retry expiration and limits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: specify the broker's durable, independently bound event topology and its persistence across broker restarts.

## Impact

- **Ownership and components:** RabbitMQ infrastructure is owned by `infra`; Core remains the only event producer, and Ticketing and Notification retain their independent consumer queues. No Web changes or new communication paths are introduced.
- **Code/configuration:** align `core/messaging.py` with the declarative topology; update `docker-compose.yml` and `.env.example`, and add broker configuration under `broker/`. Keep the existing named `rabbitmq-data` volume.
- **Contracts and events:** no payload or envelope changes to `contracts/events/core-event-v1.schema.json`; use the existing versioned exchange/queue names and Core event routing-key convention.
- **Data and migrations:** no application database changes or migrations.
- **Verification:** configuration consistency checks plus RabbitMQ integration tests using a real broker. End-to-end publisher-confirm, consumer-acknowledgement, and bounded-retry behavior is outside this change.
- **Documentation/deployment:** add broker topology and inspection guidance under `docs/`; update the local compose deployment configuration.
