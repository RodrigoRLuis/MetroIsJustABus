# RabbitMQ broker topology

## Source of truth

RabbitMQ owns the topology declaratively via `infra/rabbitmq/definitions.json`. The one-off `rabbitmq-definitions` Compose step runs `infra/rabbitmq/load-definitions.sh` once the broker is healthy: it posts the file to the Management API (`POST /api/definitions`) and exits. `core-worker` and `notification-worker` (the broker users) start only after that step exits with code 0; the core and notification APIs do not use the broker and do not wait for it. CI's `Load declarative RabbitMQ definitions` step runs the same script. The definitions declare the durable `core.events.v1` topic exchange, each consumer's durable primary, retry, and dead-letter queues and exchanges, the per-event routing keys assigned in `contracts/events/`, consumer-specific dead-letter policies, and consumer-specific retry policies (see [Delivery guarantees](#delivery-guarantees)).

Core does not declare topology or call the RabbitMQ Management API at runtime. Instead, `core/messaging.py` (`EventPublisher.publish`) publishes persistent events with `mandatory=True` and publisher confirms (`confirm_delivery`), so any unroutable event or missing topology fails explicitly rather than being silently dropped. Each message carries the event's `event_id` as its AMQP message id, its `event_type` as message type, and the event's `correlation_id`. Only `core-worker` calls it (see [Core worker and outbox relay](#core-worker-and-outbox-relay)).

The definitions are not imported at broker boot (`definitions.local.path`), because RabbitMQ then skips creating the user from `RABBITMQ_DEFAULT_USER` and `RABBITMQ_PASSWORD`, so the broker never becomes healthy and no service can authenticate. Loading through the Management API keeps that user and puts no credential in a committed file. The same step also provisions the broker's client users ([Users and permissions](#users-and-permissions)).

The import is idempotent, so the step runs on every deployment. It is also additive and will not silently delete existing queues or legacy `#` bindings. If upgrading an existing `rabbitmq-data` volume that still has stale `#` bindings or incompatible queue arguments, stop Core and both consumers, safely drain or export messages, remove stale `#` bindings or recreate the incompatible queue manually, and run the `rabbitmq-definitions` step again (`docker compose run --rm rabbitmq-definitions`).

The broker uses the `rabbitmq-data` named volume. Configure `RABBITMQ_DEFAULT_USER` and `RABBITMQ_PASSWORD` (the administrator) and the four client passwords below; `make dev-keys` fills them in a local `.env`. Do not commit or include production values in logs or PR evidence.

The broker is attached only to the Compose network `broker`, which is `internal`: no route off the host, and Docker publishes no port of a container that is on an internal network alone. Only `rabbitmq-definitions`, `core-worker`, `ticketing`, `notification-worker`, `dlq-replay` and `prometheus` (for the metrics on port 15692) join it, so web, the core and notification APIs, the databases and Grafana cannot even resolve its name. The network also sets `com.docker.network.bridge.inhibit_ipv4`, so the host has no address on it and cannot reach the broker through its container IP; `internal` alone would let it. The integration-only `docker-compose.integration.yml` override lifts `internal` and `inhibit_ipv4` and binds AMQP to `127.0.0.1:5673` and Management to `127.0.0.1:15673` for host-run tests; do not include that override in a normal deployment. `infra/deploy/check-broker-access.sh` checks this on a running stack; the CI development deployment runs it on every pull request.

## Users and permissions

Each broker client connects as its own user, with only the rights it uses ([ADR-016](adr/016-broker-access-control.md)). The permissions are committed in `definitions.json` (`permissions`); the passwords are not:

| User | Used by | Password variable | May |
|---|---|---|---|
| `core` | `core-worker` | `RABBITMQ_CORE_PASSWORD` | publish to `core.events.v1` |
| `ticketing` | `ticketing` (its trip consumer) | `RABBITMQ_TICKETING_PASSWORD` | read `ticketing.core-events.v1` |
| `notification` | `notification-worker` | `RABBITMQ_NOTIFICATION_PASSWORD` | read `notification.core-events.v1`, publish to `notification.retry` |
| `dlq-replay` | `dlq-replay` (operator tool) | `RABBITMQ_DLQ_REPLAY_PASSWORD` | read both `.dlq` queues, publish to the default exchange |

No client user may declare, delete or bind a queue or exchange, or use the management API; clients check their queue passively. RabbitMQ ties purging to the read right, so a client can purge the queue it reads, and only that one. Compose builds each client's `RABBITMQ_URL` from its own password, and refuses to start without it.

`rabbitmq-definitions` adds the users, with their passwords from the environment, to the definitions it posts, on every deployment; the document with the passwords exists only in a mode-600 temporary file inside that one-off container. Before posting, it refuses, naming the variable and never its value, a password still set to its `replace-with-` placeholder, and a client password shorter than 16 characters or holding anything but letters, digits, `.`, `_`, `~` and `-` (it goes into a URL unescaped).

**Adding a broker client:** add its user and password variable to `clients=` in `infra/rabbitmq/load-definitions.sh` and to `CLIENT_PASSWORD_VARIABLES` in `testsupport/broker.py`, its entry to `permissions` in `definitions.json`, its `RABBITMQ_URL` in `docker-compose.yml`, a placeholder in `.env.example` and the name in `BROKER_PASSWORDS` of `infra/dev_keys.py`, and the value to the VM's `.env` before merging. `tests/test_broker_topology.py` fails when these disagree.

## Run real-broker tests

CI runs the routing, unroutable-event, rejection, stale catch-all and incompatible-queue tests against its Management-enabled RabbitMQ service, after loading the definitions with `infra/rabbitmq/load-definitions.sh`. Locally, `make test-integration` starts disposable PostgreSQL and RabbitMQ containers and loads the definitions with the same script before running the tests. The script uses `curl` when the host has it and `wget` otherwise. The catch-all and incompatible-queue tests run the script themselves, so they need `RABBITMQ_MANAGEMENT_URL`. To run the routing tests against a dedicated Compose broker and also opt into the broker-restart tests, start the project from your local `.env` (`make dev-keys`; `.env.example` holds placeholders only, which the definitions step refuses) and set the test URLs:

```powershell
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test up --detach --wait --wait-timeout 90 rabbitmq
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test run --rm rabbitmq-definitions
$admin = (Select-String -Path .env -Pattern '^RABBITMQ_PASSWORD=(.*)$').Matches[0].Groups[1].Value
$env:TEST_RABBITMQ_URL = "amqp://metro:$admin@127.0.0.1:5673/"
$env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL
$env:RABBITMQ_MANAGEMENT_URL = "http://127.0.0.1:15673/api"
$env:RABBITMQ_TEST_COMPOSE_PROJECT = "broker-topology-test"
python -m pytest -q core/tests/integration/test_event_routing.py core/tests/integration/test_broker_access.py
```

The restart tests are the only tests gated by `RABBITMQ_TEST_COMPOSE_PROJECT`. They verify that a persistent event, the exchanges, queues and event routing, and the broker users and their permissions survive a real broker restart. Stop the test project without deleting its volume:

```powershell
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test down
```

## Run failure and recovery tests

`tests/system/test_broker_failure_recovery.py` checks the deployed event path with real containers (verify-broker-failure-recovery, issue #68). Through the public APIs behind the web proxy, it shows that an event waits in its queue through a broker restart, that `notification-worker` and `ticketing` catch up after being stopped, that a change made while the broker is down is delivered once it returns, and that consultation, sign-in, purchase and validation keep working while `rabbitmq` is stopped. Each test seeds its own line and passenger, and brings back every container it stopped.

The tests stop, start and restart containers, so they run only against a disposable stack on this machine: they are skipped without `SYSTEM_TEST_COMPOSE`, and fail before touching any container without `SYSTEM_TEST_DISPOSABLE_STACK=yes` or when `SYSTEM_TEST_BASE_URL` (default `http://127.0.0.1:8080`) is not on `localhost` or `127.0.0.1`. CI runs them on every development deployment, after the broker isolation check and before teardown. Never point them at production or the VM.

Locally, from a `.env` made with `make dev-keys`:

```text
make test-system
```

It starts the project `metro-system` with `docker compose --env-file .env -p metro-system up -d --build --wait`, creates a staff account for the run with `core.accounts.bootstrap_staff` and a generated password, runs `python -m pytest -m system tests/system -v`, and removes the project with `down -v`, also when a test fails. The stack publishes ports 8080, 8000 to 8002 and 3000, which must be free; stop any other local stack first, or point `SYSTEM_COMPOSE` and `SYSTEM_BASE_URL` at a Compose command with other ports. A run takes about ten minutes: one test waits for its trip's departure, at most about three minutes, because core never generates a trip that has already started.

## Inspect topology and queued messages

Run these commands from the repository root against the same project used to start the broker. For the test project above:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_exchanges -p / name type durable
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments
```

Inspect dead-letter messages before taking action. Cleanup is explicit and permanently removes all ready messages from the selected dead-letter queue:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl purge_queue -p / ticketing.core-events.v1.dlq
docker compose --env-file .env -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl purge_queue -p / notification.core-events.v1.dlq
```

Do not purge a dead-letter queue until its messages have been reviewed or otherwise handled. A message reaches a DLQ when its consumer rejects it with `requeue=False`: at once for a malformed event, or after its last retry (see [Delivery guarantees](#delivery-guarantees)). Publishing directly to a DLX does not verify rejection routing. A dead-lettered retry keeps its `retry_count` header, and the same `event_id` can appear twice if a worker stopped between scheduling a retry and acknowledging the original. Nothing replays a dead-lettered message automatically: an operator inspects and replays it with `platform_common.dlq_replay`, which resets its retries ([broker-operations.md](broker-operations.md#dead-lettered-events)). The dashboard and alerts that report dead-lettered events are described there too.

## Core worker and outbox relay

Core's API writes each event to `outbox_events` in the same transaction as the change; it never talks to the broker. The `core-worker` service (`python -m core.worker`, core image, `CORE_DATABASE_URL` and `RABBITMQ_URL`) runs core's background tasks, each on its own schedule, so that one task's failure never delays or stops another ([ADR-013](adr/013-core-background-worker.md)). Its `outbox-relay` task publishes those rows every second (TD-001 to TD-003 of `add-event-delivery-retries`, TD-002 of `add-event-publishing`):

1. In one transaction, it locks the oldest unpublished row by `occurred_at` (`FOR UPDATE SKIP LOCKED`, so a second relay during a deploy takes another row).
2. It publishes the event and waits for the broker's confirm.
3. It sets `published_at` and commits. If the publish failed, the transaction rolls back and the row stays pending, keeping its place: no newer event is published before it.

A run publishes at most 100 events, so the worker's other tasks get their turn during a large backlog; after a full run the relay runs again at once.

A broker that is unreachable, returns the event as unroutable or does not confirm it, and a core database that is unreachable, end the run. The worker retries the relay after 1, 2, 4 and 8 s and then every 8 s until it succeeds; it no longer exits, and the events wait in the outbox. Each failure is logged with the event type, `event_id` and `correlation_id` when an event was involved, never a URL or the event's data: at `WARNING` for the first four failures in a row and at `ERROR` from the fifth. From the fifth failure in a row the worker stops touching its heartbeat file, so its healthcheck (`python -m core.worker --healthcheck`) fails within 15 s and the container shows as unhealthy; it turns healthy again after the next successful run. Compose does not restart an unhealthy container, and none is needed: the relay reconnects on its next run. Core's API and its `GET /health` do not depend on the worker or the broker.

At most once a minute the relay also checks how long the oldest pending event has waited. Over 60 s, NFR-PRF-03's whole budget, it logs a `WARNING` that starts with `Publishing lags`, with that event's `event_id`, `correlation_id` and age.

Inspect it, and count the events still waiting, with:

```powershell
$project = "metroisjustabus"
docker compose --env-file .env -p $project ps core-worker
docker compose --env-file .env -p $project logs --tail 50 core-worker
docker compose --env-file .env -p $project exec core-db psql -U core -d core_db -c "SELECT count(*) AS pending, min(occurred_at) AS oldest FROM outbox_events WHERE published_at IS NULL"
```

An unroutable row blocks every row behind it. That is deliberate, because skipping it would drop the event silently or reorder the changes to one trip or disruption. Its `ERROR` line names the event type. Fix the binding in `infra/rabbitmq/definitions.json` (and in `contracts/events/`), then load the definitions again with `docker compose --env-file .env -p $project run --rm rabbitmq-definitions`. The relay publishes the row on its next retry, at most 8 s later.

**Outbox purge.** The worker's `outbox-purge` task deletes, every hour, the events published more than 7 days ago, in batches of 500, each in its own transaction. It never deletes a pending event, and it keeps running while publishing fails. Each run logs one `INFO` line, `Purged <n> outbox events published before <instant>.` The policy and its reasons are in [data-retention.md](data-retention.md).

**Audit anonymisation.** The worker's `audit-anonymise` task runs once a day. On every audit entry older than two calendar years, in UTC, it sets `actor_account_id` to null, in batches of 500, each in its own transaction. The rest of the entry is kept. An unavailable database is retried on the task's own backoff, like the other tasks, and the next run continues where the last one stopped. Each run logs one `INFO` line, `Anonymised the actor of <n> audit entries before <instant>.` The policy is in [data-retention.md](data-retention.md).

**Renamed service.** `core-worker` replaced `core-dispatcher`. The production deployment and its rollback run `up --remove-orphans`, which stops the old container. After a manual `up` without that flag, the old `core-dispatcher` keeps publishing next to `core-worker`. This is safe, because both claim rows with `SKIP LOCKED`, but it wastes a broker connection. Remove it with:

```powershell
docker compose --env-file .env -p $project up -d --remove-orphans
```

**First deployment.** Before `add-event-delivery-retries` nothing published the outbox, so on its first start the relay publishes every row written since the outbox was introduced. Consumers deduplicate and ignore stale changes, but notification would still record changes that were never delivered at the time. To skip that backlog, mark the existing rows as published **before** the first start of the relay:

```powershell
docker compose --env-file .env -p $project exec core-db psql -U core -d core_db -c "UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL"
```

## Delivery guarantees

Every core event goes through four hand-offs. Each one finishes only after the next has taken the event safely:

```
core API            core-worker (relay)          RabbitMQ                    consumer worker
change + outbox --> publish, wait for confirm --> persistent message in --> commit the outcome,
row, one commit     then mark published_at        durable queue              then acknowledge
```

So an event is never lost between core's commit and the consumer's commit: if any step fails, the step before it still holds the event and tries again (outbox row, unacknowledged message, retry copy). The price is that **delivery is at least once and possibly out of order**:

| Source | What a consumer sees |
|---|---|
| The relay stops after the broker confirmed and before its mark committed | The same event (same `event_id`) published again |
| A consumer stops after its commit and before its acknowledgement | The same event delivered again |
| A consumer stops after scheduling a retry and before acknowledging the original | The same event from the primary queue and from the retry queue |
| A retry delay (1, 2, 4 or 8 s) | An event arrives after events that occurred later |
| Two relays during a deploy | Two events published in a different order from their `occurred_at` |

Every consumer must therefore follow three rules. Notification follows them today; ticketing must follow them when it consumes `ticketing.core-events.v1`:

1. **Acknowledge only after the event's outcome is committed** in the consumer's own database.
2. **Deduplicate on `event_id`**: record it in the same transaction as the effect, and acknowledge an event whose `event_id` is already recorded without applying it again. Do not deduplicate on the AMQP message id: the contract defines `event_id`.
3. **Ignore stale changes**: keep, for each resource, the `occurred_at` of the newest change applied, compare instants in UTC, and treat an older event as processed without effect.

**Retries.** A consumer that cannot process a valid event for any reason other than its own database being unavailable publishes a copy to its `<consumer>.retry` exchange, with the header `retry_count` and a per-message expiration, and acknowledges the original once the copy is confirmed. The copy waits in `<consumer>.core-events.v1.retry`. That queue's `<consumer>-retry` policy dead-letters an expired message through the default exchange to `<consumer>.core-events.v1` only: back through `core.events.v1` a trip event would reach the other consumer again. The policy's `message-ttl` of 8 s caps the wait, also for a message without its own expiration. RabbitMQ expires messages only at the head of a queue, so a short delay can wait behind a longer one, but never past 8 s. After the fourth retry the consumer rejects the event without requeue, and it reaches the consumer's DLQ. A database outage is not retried this way: the consumer requeues the event and exits, so an outage does not push every queued event into the DLQ. Notification's version of this is described in [notification.md](notification.md#event-worker).

These tests prove each part of the guarantee:

| Guarantee | Tests |
|---|---|
| Confirm before mark; failed publish stays pending, in order | `core/tests/test_relay.py`, `core/tests/integration/test_outbox_relay.py` |
| A retry copy returns only to its own consumer, within the ceiling | `test_nfr_com_05_expired_retry_returns_to_own_queue_only`, `test_nfr_com_05_retry_without_expiration_returns_within_ceiling` (`core/tests/integration/test_event_routing.py`) |
| Bounded retry, then the DLQ, without blocking the queue | `test_nfr_com_05_event_fails_once_then_processed_once`, `test_nfr_com_05_failing_event_reaches_notification_dlq_only`, `test_nfr_com_06_stop_after_retry_copy_applies_once` (`notification/tests/integration/test_event_worker.py`) |
| The whole chain, duplicates and reordering | `test_nfr_rel_02_committed_event_reaches_notification_through_relay`, `test_nfr_com_06_republished_outbox_event_applied_once`, `test_nfr_rel_06_retried_event_behind_newer_change_recorded_stale` (`tests/integration/test_core_to_notification_events.py`) |
| Messages in a retry queue survive a broker restart | `test_nfr_rel_02_persistent_event_survives_broker_restart` (opt-in, see above) |
