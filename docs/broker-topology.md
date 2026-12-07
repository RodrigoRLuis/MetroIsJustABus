# RabbitMQ broker topology

## Source of truth

Core owns the topology at runtime in `core/messaging.py`. It declares the durable `core.events.v1` topic exchange, each consumer's durable primary, retry, and dead-letter queues, and the per-event routing keys assigned in `contracts/events/`. It removes stale `#` bindings idempotently; RabbitMQ does not import topology definitions at startup.

Core installs a consumer-specific dead-letter policy through the RabbitMQ Management API. The policy routes a primary queue's rejected, non-requeued deliveries to that consumer's dead-letter exchange without changing queue declaration arguments. Core checks existing queue arguments before declaring topology; incompatible legacy arguments fail startup with migration guidance. Do not delete queues or messages automatically: stop Core and both consumers, safely drain or export messages, and recreate an incompatible queue manually only after confirming it is empty.

The Management API policy update uses a five-second timeout and at most three attempts with bounded backoff. If the policy cannot be applied, topology initialization raises an explicit error and the publisher does not send the event. The current Core health endpoint is not coupled to lazy publisher initialization; readiness gating is deferred to issue #54, which will wire the outbox dispatcher.

The broker uses the `rabbitmq-data` named volume. Configure `RABBITMQ_DEFAULT_USER`, `RABBITMQ_PASSWORD`, `RABBITMQ_URL`, and `RABBITMQ_MANAGEMENT_URL`; the broker user and password must match the credentials in `RABBITMQ_URL`. Before merge and deployment, an authorized VM operator must ensure that `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL` are present in `/opt/metroisjustabus/.env`. Do not commit or include production values in logs or PR evidence. The default Compose configuration does not publish RabbitMQ or Management ports on the host. The integration-only `docker-compose.integration.yml` override binds AMQP to `127.0.0.1:5673` and Management to `127.0.0.1:15673` for host-run tests; do not include that override in a normal deployment.

## Run real-broker tests

CI runs the routing, rejection, and incompatible-queue tests against its Management-enabled RabbitMQ service. Locally, `make test-integration` starts disposable PostgreSQL and RabbitMQ containers. To run the routing tests against a dedicated Compose broker and also opt into the broker-restart test, start the project and set the test URLs:

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test up --detach --wait --wait-timeout 90 rabbitmq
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
