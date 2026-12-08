# RabbitMQ broker topology

## Source of truth

RabbitMQ owns the topology declaratively via `infra/rabbitmq/definitions.json`. The one-off `rabbitmq-definitions` Compose step runs `infra/rabbitmq/load-definitions.sh` once the broker is healthy: it posts the file to the Management API (`POST /api/definitions`) and exits. Core and `notification-worker` (the broker users) start only after that step exits with code 0. CI's `Load declarative RabbitMQ definitions` step runs the same script. The definitions declare the durable `core.events.v1` topic exchange, each consumer's durable primary, retry, and dead-letter queues and exchanges, the per-event routing keys assigned in `contracts/events/`, and consumer-specific dead-letter policies.

Core does not declare topology or call the RabbitMQ Management API at runtime. Instead, `core/messaging.py` (`EventPublisher.publish`) publishes persistent events with `mandatory=True` and publisher confirms (`confirm_delivery`), so any unroutable event or missing topology fails explicitly rather than being silently dropped.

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

Do not purge a dead-letter queue until its messages have been reviewed or otherwise handled. A message reaches a DLQ when its consumer rejects it with `requeue=False`; publishing directly to a DLX does not verify rejection routing. Retry queues are provisioned but automatic retry, backoff, TTL, and retry limits are not configured here. Issue #65 owns those delivery semantics; do not treat a message sitting in a retry queue as an automatic retry cycle.
