# Message Broker Operations

The development broker is RabbitMQ 4, started by `docker-compose.yml`. It runs on the internal `metro-internal` network and keeps broker state in the named `rabbitmq-data` volume.

## Start

Copy `.env.example` to `.env` and replace credentials before sharing the environment. The committed example values are for local development only.

```powershell
Copy-Item .env.example .env
docker compose up -d rabbitmq rabbitmq-init
docker compose wait rabbitmq-init
docker compose ps -a
```

The `rabbitmq` service must be `healthy` and `rabbitmq-init` must exit with status `0`. The init service imports `infra/rabbitmq/definitions.json` after the broker healthcheck passes; no manual topology commands are required.

## Connection

- AMQP host: `rabbitmq`
- AMQP port: `5672`
- Management API host: `rabbitmq`
- Management API port: `15672`
- Exchange: `core.events.v1`
- Consumer queues: `ticketing.core.events.v1` and `notification.core.events.v1`
- Dead-letter queues: `ticketing.core.events.dead` and `notification.core.events.dead`

Applications use `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS` and `RABBITMQ_DEFAULT_VHOST`. Production credentials must come from deployment secrets and must not be committed.

## Verify

```powershell
docker compose ps -a
docker compose logs rabbitmq-init --no-log-prefix
docker compose exec rabbitmq rabbitmq-diagnostics -q check_running
docker compose exec rabbitmq rabbitmqctl list_exchanges name type durable
docker compose exec rabbitmq rabbitmqctl list_queues name durable
```

The exchange and consumer queues must be durable. A topology import failure leaves `rabbitmq-init` with a non-zero exit code and must block promotion.

## Recovery and Rollback

To restart the broker while preserving pending messages:

```powershell
docker compose restart rabbitmq
docker compose ps -a
```

To remove only containers and the network while preserving broker data:

```powershell
docker compose down
```

Do not use `docker compose down --volumes` in an environment containing data that must be recovered. That command deletes the local `rabbitmq-data` volume. Before a topology rollback, stop publishers and consumers, restore the compatible definitions/configuration, restart RabbitMQ, and verify both durable queues before resuming consumers.

Dead-letter queues are consumer-specific and follow the bounded retry topology in `infra/rabbitmq/definitions.json`. Retain dead-letter messages for seven days by default in the operational environment; replay and quarantine procedures belong to the owning service runbook.
