# Proposal

## Why

Core events need durable, independent delivery to Ticketing and Notification. The current platform contract requires per-consumer, per-event routing owned by Core; the archived change's catch-all bindings and broker-imported definitions conflict with TD-013 and the current `main` branch.

Requirements: NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-REL-02 (Must), NFR-DEP-03 (Must)

## What Changes

- Make `core/messaging.py` the single runtime owner of the RabbitMQ topology: declare the exchange and durable consumer queues, bind only event types assigned in `contracts/events/`, and remove stale `#` bindings.
- Keep consumer-specific durable retry and dead-letter destinations. A rejected, non-requeued message must reach that consumer's DLQ; retry backoff, timing, expiration and limits remain in #65.
- Run routing and rejection integration tests through the existing `rabbitmq_url` fixture and `integration` marker, with CI exercising them against its RabbitMQ service. Keep broker-restart testing behind an explicit test-project opt-in.
- Align Compose and `.env.example` with `RABBITMQ_PASSWORD`; remove the competing definitions-import path so topology has one owner.
- Preserve the named broker volume and document topology inspection and recovery.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: specify runtime-owned, per-event routing through durable consumer queues and consumer-specific dead-letter destinations.

## Impact

- **Components:** Core owns declarations; RabbitMQ routes to Ticketing and Notification.
- **Code/configuration:** `core/messaging.py`, Compose broker configuration, `.env.example`, CI integration tests and test fixtures.
- **Contracts/events:** use existing event-type routing metadata in `contracts/events/`; no payload or envelope changes.
- **Data/migrations:** no application database changes or migrations; retain `rabbitmq-data`.
- **Verification/docs:** real-broker routing and rejected-message-to-DLQ tests in CI; restart test opt-in; update broker operations documentation.
