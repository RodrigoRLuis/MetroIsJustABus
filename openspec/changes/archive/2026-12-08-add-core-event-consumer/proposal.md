# Proposal

## Why

Core publishes its changes to RabbitMQ, and the broker routes the ones notification needs to the durable queue
`notification.core-events.v1`. Nothing consumes that queue yet. Matching (#43) and delivery (#44) need a
consumer that loses no event and applies none twice, and two earlier changes left work for it. ADR-007 decides
that an account's subscriptions, preferences and notifications are deleted on `core.account.deleted`.
`add-subscriptions-and-preferences` (#41) and `add-notification-history` (#45) both deferred that deletion to
this consumer. This change implements issue #42 (FEAT-NOT-03): a worker that consumes core events reliably,
deduplicates them, ignores stale ones, rejects malformed ones, and deletes an account's data with the account.

This change builds on `add-subscriptions-and-preferences` (the `subscriptions` and `notification_preferences`
tables) and `add-notification-history` (the `notifications` table). Both must merge first. It does not decide
how notification learns line, stop and trip relations: that is #43's ADR with the core owner. Events other than
`core.account.deleted` are consumed and recorded with no further effect until #43 adds matching.

Requirements: FR-NOT-05 (Must), FR-ACC-05 (Could), NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must),
NFR-COM-06 (Must), NFR-COM-08 (Should), NFR-REL-06 (Should), NFR-AVL-01 (Must), NFR-AVL-04 (Should),
NFR-SEC-06 (Must), NFR-SEC-08 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-OBS-01 (Must),
NFR-OBS-03 (Should), NFR-OBS-04 (Must), NFR-DEP-08 (Should)

## What Changes

- A notification worker, `python -m notification.worker`, runs as the new compose service
  `notification-worker` from the notification image. It consumes `notification.core-events.v1` one event at a
  time and acknowledges an event only after its outcome is committed. An event published while the worker is
  stopped or restarting waits in the queue and is processed afterwards.
- Every message is validated against its contract in `contracts/events/`: the envelope, `event_version` 1, and
  the data schema of an event type routed to notification. Fields the contract does not define are ignored. A
  message that fails is rejected without requeue and logged with its reason, and the next event is processed.
- Each event's `event_id` is recorded in `processed_events` in the same transaction as its effect, so a
  repeated delivery has no second effect.
- For each line, stop, trip, schedule and disruption, notification keeps the `occurred_at` of the newest change
  it consumed, in the new table `latest_changes` (migration `005_latest_changes`). An older change that arrives
  later is recorded as stale and has no effect.
- `core.account.deleted` deletes the account's subscriptions, preferences and notifications in one
  transaction. Notification keeps no record of the account id, and the logs never contain it.
- Failures: each database attempt is limited to 2 s, and failed attempts are retried after 1, 2, 4 and 8 s. If
  every attempt fails, the event goes back to the queue and the worker exits, so that the container restarts.
  A lost broker connection is reopened after the same delays.
- The worker reports its health to compose through a heartbeat file and logs JSON lines with each event's
  `correlation_id`. The notification API no longer receives `RABBITMQ_URL` and no longer waits for the broker,
  because it never uses it.

## Capabilities

### New Capabilities

None. `notifications` is created by `add-notification-history`, which merges first.

### Modified Capabilities

- `notifications`: adds the consumption of core events (no loss, at most once, stale and malformed events),
  the deletion of an account's data, and the isolation and health of the worker. Matching (#43) and delivery
  (#44) will build on this consumer.

## Impact

- **notification** (owner of `notifications`): new package `notification/events/` (contract validation,
  service and repository), the worker entry point `notification/worker.py`, migration
  `notification/migrations/005_latest_changes.sql` with its rollback, `jsonschema` and `rfc3339-validator` in
  `notification/requirements.txt`, and the event contracts copied into the image by `notification/Dockerfile`.
  The foundation stub `notification/consumer.py` stays, because a foundation test still imports it. #107
  tracks its removal with that test's authors.
- **shared**: `platform_common.db.connect` takes an optional statement timeout. The default stays 150 ms, so
  the existing callers do not change.
- **core**: no code change. Core's routing (`core/messaging.py`) already declares the queue and its bindings,
  and the worker declares the same durable queue so that it can start first. Until core relays its outbox,
  where #83 already writes `core.account.deleted`, the worker has nothing to consume in a deployed system.
  The core owner is asked to review this reliance on core's topology.
- **ticketing, web**: no change.
- **contracts/**: no change. The worker reads `contracts/events/` and `contracts/schemas/`, and it takes the
  event types and the queue it consumes from their `x-consumers` and `x-queues`.
- **Events**: consumes the 19 event types routed to `notification.core-events.v1`. Produces none.
- **Migrations**: `005_latest_changes`, additive. The previous release keeps working against it.
- **Tests**: unit tests (contract validation, service rules, worker behaviour with a fake broker), integration
  tests against a real RabbitMQ and PostgreSQL (worker down, restart, duplicates, crash between commit and
  acknowledgement, stale and malformed events, database down, account deletion), an end-to-end test from core's
  publisher to the worker, and deployment configuration tests.
- **Deployment configuration**: new compose service `notification-worker` with a healthcheck. The
  `notification` service loses `RABBITMQ_URL` and its dependency on `rabbitmq`. CI's development deployment
  starts and health-checks the new service without any workflow change.
- **Documents**: `docs/notification.md` (the worker, the event handling rules, failure behaviour, health,
  retention of `processed_events` and `latest_changes`, account deletion, configuration).
