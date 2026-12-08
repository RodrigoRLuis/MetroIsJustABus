# Proposal

## Why

Core must own a durable RabbitMQ topology that obeys the platform's versioned contracts and allowed communication paths. The current change also needs explicit failure behavior for Management API outages and a safe production configuration migration.

Requirements: NFR-ARC-04 (Must), NFR-ARC-05 (Must), NFR-COM-01 (Must), NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-REL-02 (Must), NFR-DEP-03 (Must)

## What Changes

- Make `core/messaging.py` the runtime owner of RabbitMQ topology declarations: the durable exchange, independent consumer queues, contract-assigned event bindings, and consumer-specific dead-letter policies.
- Keep queue declarations compatible with existing durable queues. A topology initialization failure must fail the publish operation before an event is sent.
- Test rejected-message-to-DLQ behavior and Management API failure behavior. Keep automatic retry timing, backoff policy, expiration and limits in #65.
- Require `RABBITMQ_MANAGEMENT_URL` and `RABBITMQ_DEFAULT_USER` in Compose. Document that both must be present in the production VM `.env` before merge.
- Run real-broker routing and rejection tests in CI; keep broker-restart verification opt-in with a dedicated test project.
- Remove the competing definitions-import path, retain the named broker volume, and update topology operations documentation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: specify versioned contracts and approved communication paths, runtime-owned per-event routing, durable consumer queues, dead-letter behavior, and failure behavior when topology policy setup is unavailable.

## Impact

- **Components:** Core owns topology setup; RabbitMQ routes events independently to Ticketing and Notification.
- **Code/configuration:** `core/messaging.py`, Compose broker configuration, `.env.example`, CI integration tests and fixtures.
- **Contracts/events:** use existing event-type routing metadata and schemas in `contracts/events/`; no payload or envelope changes.
- **Deployment:** the VM operator must add `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL` to `/opt/metroisjustabus/.env` before merge; no production secret is committed.
- **Data/migrations:** no application database changes or migrations; retain `rabbitmq-data`.
- **Verification/docs:** real-broker routing and rejection tests, an opt-in restart test, and updated broker operations documentation.
