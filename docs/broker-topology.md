# RabbitMQ broker topology

## Source of truth

`broker/definitions.json` defines the durable `core.events.v1` topic exchange, separate Ticketing and Notification event queues, and each consumer's retry and dead-letter exchanges and queues. Core publishes to the versioned exchange; it does not declare consumer-owned queues. RabbitMQ loads the definitions from the read-only `broker` mounts in `docker-compose.yml`.

The broker uses its existing `rabbitmq-data` named volume. RabbitMQ does not seed the default user when definitions are configured, so `broker/start-with-user.sh` waits for the broker application to start and then creates or updates the user from `RABBITMQ_DEFAULT_USER` and `RABBITMQ_DEFAULT_PASS`, with permissions on `/`. Those values come from the Compose environment; credentials are not stored in `definitions.json`. Keep the credentials in `RABBITMQ_URL` synchronized with the broker user and password. The healthcheck verifies that the application is running and the configured user has permissions before dependent services start.

The default Compose configuration does not publish RabbitMQ or Management ports on the host. The integration-only `docker-compose.integration.yml` override binds AMQP to `127.0.0.1:5673` for host-run tests; do not include that override in a normal deployment.

## Run real-broker tests

From the repository root, start a dedicated broker project with the loopback-only test override:

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test up --detach --wait --wait-timeout 90 rabbitmq
$env:RABBITMQ_TEST_URL = "amqp://metro:metro_dev_password@127.0.0.1:5673/"
$env:RABBITMQ_TEST_COMPOSE_PROJECT = "broker-topology-test"
python -m pytest -q tests/test_broker_topology.py
```

The test suite verifies independent fan-out, consumer isolation, consumer-specific dead-letter routing, and that a persistent event remains available after the dedicated broker container is restarted. Stop the test project without deleting its volume:

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test down
```

## Inspect topology and queued messages

Run these commands from the repository root against the same project used to start the broker. For the test project above:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env.example -p $project exec rabbitmq rabbitmqctl list_exchanges -p / name type durable
docker compose --env-file .env.example -p $project exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged
docker compose --env-file .env.example -p $project exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments
```

Inspect dead-letter messages before taking action. Cleanup is explicit and permanently removes all ready messages from the selected dead-letter queue:

```powershell
$project = "broker-topology-test"
docker compose --env-file .env.example -p $project exec rabbitmq rabbitmqctl purge_queue -p / ticketing.core-events.v1.dlq
docker compose --env-file .env.example -p $project exec rabbitmq rabbitmqctl purge_queue -p / notification.core-events.v1.dlq
```

Do not purge a dead-letter queue until its messages have been reviewed or otherwise handled. This topology does not define publisher confirms, consumer acknowledgements, retry timing or limits, or automatic dead-letter cleanup. Retry queues have no queue-level TTL; #65 must set retry timing and per-message expiration before messages are automatically returned to a primary queue.
