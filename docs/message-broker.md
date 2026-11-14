# Message Broker Operations

The development broker is RabbitMQ 4, configured via `docker-compose.yml`. It runs on the internal `app` bridge network and persists broker state in the named volume `rabbitmq-data`.

## Startup

Copy `.env.example` to `.env` before running the compose topology:

```powershell
Copy-Item .env.example .env
docker compose up -d rabbitmq
docker compose ps rabbitmq
```

The `rabbitmq` service must report `healthy`. The broker automatically imports declarative exchanges, queues, and bindings from `infra/rabbitmq/definitions.json` via `infra/rabbitmq/rabbitmq.conf` on startup.

## Topology & Connection

- **AMQP Host:** `rabbitmq` (within compose network) or `localhost` (from host)
- **AMQP Port:** `5672`
- **Management UI Port:** `15672` (default user: `metro`, password: `metro_dev_password`)
- **Topic Exchange:** `core.events.v1`
- **Consumer Queues:**
  - `ticketing.core.events.v1`
  - `notification.core.events.v1`
- **Dead-Letter Exchange:** `core.events.dlx`
- **Dead-Letter Queues:**
  - `ticketing.core.events.dead`
  - `notification.core.events.dead`
- **Retry Queues:**
  - `ticketing.core.events.retry.1` (1s TTL)
  - `ticketing.core.events.retry.2` (2s TTL)
  - `ticketing.core.events.retry.3` (4s TTL)
  - `notification.core.events.retry.1` (1s TTL)
  - `notification.core.events.retry.2` (2s TTL)
  - `notification.core.events.retry.3` (4s TTL)

Applications read connection settings from `RABBITMQ_URL` (`amqp://<user>:<password>@<host>:<port>/`). Production secrets must be injected at deployment and must never be committed.

## Operational Verification

Verify the broker health and declared topology:

```powershell
docker compose ps rabbitmq
docker compose exec rabbitmq rabbitmq-diagnostics -q ping
docker compose exec rabbitmq rabbitmqctl list_exchanges name type durable
docker compose exec rabbitmq rabbitmqctl list_queues name durable
```

Both the exchange `core.events.v1` and consumer queues must be listed as durable (`true`).

## Recovery and Rollback

To restart the broker while preserving pending messages:

```powershell
docker compose restart rabbitmq
```

To stop containers while preserving volume data:

```powershell
docker compose down
```

> **Warning:** Do not run `docker compose down -v` or `docker compose down --volumes` in environments with unconsumed messages, as that destroys the `rabbitmq-data` volume.

Before rolling back broker topology changes, stop event publishers and consumers, revert `infra/rabbitmq/definitions.json`, restart RabbitMQ, and verify queue readiness before resuming consumers. Retain dead-letter messages in `*.dead` queues for 7 days by default per operational retention policies.
