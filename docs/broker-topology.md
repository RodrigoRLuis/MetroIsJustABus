# RabbitMQ broker topology

## Source of truth

RabbitMQ owns the topology declaratively via `infra/rabbitmq/definitions.json`. The one-off `rabbitmq-definitions` Compose step runs `infra/rabbitmq/load-definitions.sh` once the broker is healthy: it posts the file to the Management API (`POST /api/definitions`) and exits. `core-dispatcher` and `notification-worker` (the broker users) start only after that step exits with code 0; the core and notification APIs do not use the broker and do not wait for it. CI's `Load declarative RabbitMQ definitions` step runs the same script. The definitions declare the durable `core.events.v1` topic exchange, each consumer's durable primary, retry, and dead-letter queues and exchanges, the per-event routing keys assigned in `contracts/events/`, consumer-specific dead-letter policies, and consumer-specific retry policies (see [Delivery guarantees](#delivery-guarantees)).

Core does not declare topology or call the RabbitMQ Management API at runtime. Instead, `core/messaging.py` (`EventPublisher.publish`) publishes persistent events with `mandatory=True` and publisher confirms (`confirm_delivery`), so any unroutable event or missing topology fails explicitly rather than being silently dropped. Each message carries the event's `event_id` as its AMQP message id and the event's `correlation_id`. Only `core-dispatcher` calls it (see [Core outbox dispatcher](#core-outbox-dispatcher)).

The definitions are not imported at broker boot (`definitions.local.path`), because RabbitMQ then skips creating the user from `RABBITMQ_DEFAULT_USER` and `RABBITMQ_PASSWORD`, so the broker never becomes healthy and no service can authenticate. Loading through the Management API keeps that user and puts no credential in a committed file.

The import is idempotent, so the step runs on every deployment. It is also additive and will not silently delete existing queues or legacy `#` bindings. If upgrading an existing `rabbitmq-data` volume that still has stale `#` bindings or incompatible queue arguments, stop Core and both consumers, safely drain or export messages, remove stale `#` bindings or recreate the incompatible queue manually, and run the `rabbitmq-definitions` step again (`docker compose run --rm rabbitmq-definitions`).

The broker uses the `rabbitmq-data` named volume. Configure `RABBITMQ_DEFAULT_USER`, `RABBITMQ_PASSWORD`, and `RABBITMQ_URL`; the broker user and password must match the credentials in `RABBITMQ_URL`. Do not commit or include production values in logs or PR evidence. The default Compose configuration does not publish RabbitMQ or Management ports on the host. The integration-only `docker-compose.integration.yml` override binds AMQP to `127.0.0.1:5673` and Management to `127.0.0.1:15673` for host-run tests; do not include that override in a normal deployment.

## Run real-broker tests

CI runs the routing, unroutable-event, rejection, stale catch-all and incompatible-queue tests against its Management-enabled RabbitMQ service, after loading the definitions with `infra/rabbitmq/load-definitions.sh`. Locally, `make test-integration` starts disposable PostgreSQL and RabbitMQ containers and loads the definitions with the same script before running the tests. The script uses `curl` when the host has it and `wget` otherwise. The catch-all and incompatible-queue tests run the script themselves, so they need `RABBITMQ_MANAGEMENT_URL`. To run the routing tests against a dedicated Compose broker and also opt into the broker-restart test, start the project and set the test URLs:

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test up --detach --wait --wait-timeout 90 rabbitmq
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test run --rm rabbitmq-definitions
$env:TEST_RABBITMQ_URL = "amqp://metro:metro_dev_password@127.0.0.1:5673/"
$env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL
$env:RABBITMQ_MANAGEMENT_URL = "http://127.0.0.1:15673/api"
$env:RABBITMQ_TEST_COMPOSE_PROJECT = "broker-topology-test"
python -m pytest -q core/tests/integration/test_event_routing.py
```

The restart test is the only test gated by `RABBITMQ_TEST_COMPOSE_PROJECT`. It verifies that a persistent event and the exchanges, queues, and event routing survive a real broker restart. Stop the test project without deleting its volume:

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test down
```

## Inspect topology and queued messages

Run these commands from the repository root against the same project used to start the broker. For the test project above:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_exchanges -p / name type durable
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments
```

Inspect dead-letter messages before taking action. Cleanup is explicit and permanently removes all ready messages from the selected dead-letter queue:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl purge_queue -p / ticketing.core-events.v1.dlq
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl purge_queue -p / notification.core-events.v1.dlq
```

Do not purge a dead-letter queue until its messages have been reviewed or otherwise handled. A message reaches a DLQ when its consumer rejects it with `requeue=False`: at once for a malformed event, or after its last retry (see [Delivery guarantees](#delivery-guarantees)). Publishing directly to a DLX does not verify rejection routing. A dead-lettered retry keeps its `retry_count` header, and the same `event_id` can appear twice if a worker stopped between scheduling a retry and acknowledging the original. Nothing replays a dead-lettered message automatically.

## Core outbox dispatcher

Core's API writes each event to `outbox_events` in the same transaction as the change; it never talks to the broker. The `core-dispatcher` service (`python -m core.dispatcher`, core image, `CORE_DATABASE_URL` and `RABBITMQ_URL`) publishes those rows (TD-001 to TD-003 of `add-event-delivery-retries`):

1. In one transaction, it locks the oldest unpublished row by `occurred_at` (`FOR UPDATE SKIP LOCKED`, so a second dispatcher during a deploy takes another row).
2. It publishes the event and waits for the broker's confirm.
3. It sets `published_at` and commits. If the publish failed, the transaction rolls back and the row stays pending, keeping its place: no newer event is published before it.

A broker that is unreachable, returns the event as unroutable or does not confirm it, and a core database that is unreachable, are retried after 1, 2, 4 and 8 s. After the fifth failed attempt the dispatcher logs one `ERROR` line (event type, `event_id` and `correlation_id` when an event was involved, never a URL) and exits with status 1; `restart: unless-stopped` starts it again, and the events wait in the outbox. While idle it polls every second. Its healthcheck (`python -m core.dispatcher --healthcheck`) passes while its heartbeat file changed in the last 15 s, so a dispatcher stuck in retries shows as unhealthy.

Inspect it, and count the events still waiting, with:

```powershell
$project = "metroisjustabus"
docker compose --env-file .env -p $project ps core-dispatcher
docker compose --env-file .env -p $project logs --tail 50 core-dispatcher
docker compose --env-file .env -p $project exec core-db psql -U core -d core_db -c "SELECT count(*) AS pending, min(occurred_at) AS oldest FROM outbox_events WHERE published_at IS NULL"
```

An unroutable row blocks every row behind it. That is deliberate, because skipping it would drop the event silently. Its `ERROR` line names the event type. Fix the binding in `infra/rabbitmq/definitions.json` (and in `contracts/events/`), then load the definitions again with `docker compose --env-file .env -p $project run --rm rabbitmq-definitions`. The dispatcher publishes the row on its next run.

Published rows are kept as the record of what core emitted and when. No job deletes them yet.

**First deployment.** Before this change nothing published the outbox, so on its first start the dispatcher publishes every row written since the outbox was introduced. Consumers deduplicate and ignore stale changes, but notification would still record changes that were never delivered at the time. To skip that backlog, mark the existing rows as published **before** the first start of `core-dispatcher`:

```powershell
docker compose --env-file .env -p $project exec core-db psql -U core -d core_db -c "UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL"
```

## Delivery guarantees

Every core event goes through four hand-offs. Each one finishes only after the next has taken the event safely:

```
core API            core-dispatcher              RabbitMQ                    consumer worker
change + outbox --> publish, wait for confirm --> persistent message in --> commit the outcome,
row, one commit     then mark published_at        durable queue              then acknowledge
```

So an event is never lost between core's commit and the consumer's commit: if any step fails, the step before it still holds the event and tries again (outbox row, unacknowledged message, retry copy). The price is that **delivery is at least once and possibly out of order**:

| Source | What a consumer sees |
|---|---|
| The dispatcher stops after the broker confirmed and before its mark committed | The same event (same `event_id`) published again |
| A consumer stops after its commit and before its acknowledgement | The same event delivered again |
| A consumer stops after scheduling a retry and before acknowledging the original | The same event from the primary queue and from the retry queue |
| A retry delay (1, 2, 4 or 8 s) | An event arrives after events that occurred later |
| Two dispatchers during a deploy | Two events published in a different order from their `occurred_at` |

Every consumer must therefore follow three rules. Notification follows them today; ticketing must follow them when it consumes `ticketing.core-events.v1`:

1. **Acknowledge only after the event's outcome is committed** in the consumer's own database.
2. **Deduplicate on `event_id`**: record it in the same transaction as the effect, and acknowledge an event whose `event_id` is already recorded without applying it again. Do not deduplicate on the AMQP message id: the contract defines `event_id`.
3. **Ignore stale changes**: keep, for each resource, the `occurred_at` of the newest change applied, compare instants in UTC, and treat an older event as processed without effect.

**Retries.** A consumer that cannot process a valid event for any reason other than its own database being unavailable publishes a copy to its `<consumer>.retry` exchange, with the header `retry_count` and a per-message expiration, and acknowledges the original once the copy is confirmed. The copy waits in `<consumer>.core-events.v1.retry`. That queue's `<consumer>-retry` policy dead-letters an expired message through the default exchange to `<consumer>.core-events.v1` only: back through `core.events.v1` a trip event would reach the other consumer again. The policy's `message-ttl` of 8 s caps the wait, also for a message without its own expiration. RabbitMQ expires messages only at the head of a queue, so a short delay can wait behind a longer one, but never past 8 s. After the fourth retry the consumer rejects the event without requeue, and it reaches the consumer's DLQ. A database outage is not retried this way: the consumer requeues the event and exits, so an outage does not push every queued event into the DLQ. Notification's version of this is described in [notification.md](notification.md#event-worker).

These tests prove each part of the guarantee:

| Guarantee | Tests |
|---|---|
| Confirm before mark; failed publish stays pending, in order | `core/tests/test_dispatcher.py`, `core/tests/integration/test_outbox_dispatch.py` |
| A retry copy returns only to its own consumer, within the ceiling | `test_nfr_com_05_expired_retry_returns_to_own_queue_only`, `test_nfr_com_05_retry_without_expiration_returns_within_ceiling` (`core/tests/integration/test_event_routing.py`) |
| Bounded retry, then the DLQ, without blocking the queue | `test_nfr_com_05_event_fails_once_then_processed_once`, `test_nfr_com_05_failing_event_reaches_notification_dlq_only`, `test_nfr_com_06_stop_after_retry_copy_applies_once` (`notification/tests/integration/test_event_worker.py`) |
| The whole chain, duplicates and reordering | `test_nfr_rel_02_committed_event_reaches_notification_through_dispatcher`, `test_nfr_com_06_republished_outbox_event_applied_once`, `test_nfr_rel_06_retried_event_behind_newer_change_recorded_stale` (`tests/integration/test_core_to_notification_events.py`) |
| Messages in a retry queue survive a broker restart | `test_nfr_rel_02_persistent_event_survives_broker_restart` (opt-in, see above) |
