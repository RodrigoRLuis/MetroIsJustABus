# Broker Topology

This document describes the RabbitMQ topology used to carry domain events from Core
to Ticketing and Notification.

> **Requirements:** NFR-COM-02, NFR-REL-02, NFR-DEP-03

## Overview

Core is the only event producer. It publishes domain events (trip changes, disruption
updates, schedule modifications) to a **topic exchange**. Each consumer service has its
own **durable queue** bound to that exchange, so events are delivered independently to
each consumer. If a consumer is slow or down, the other is unaffected.

```
                                ┌──────────────────────┐
                                │   core.events        │
                                │   (topic exchange)    │
                                └──┬───────────────┬───┘
                      core.#       │               │       core.#
                   ┌───────────────┘               └───────────────┐
                   ▼                                               ▼
        ┌─────────────────────┐                         ┌─────────────────────────┐
        │  ticketing.events   │                         │  notification.events    │
        │  (durable queue)    │                         │  (durable queue)        │
        └────────┬────────────┘                         └────────┬────────────────┘
                 │ nack(requeue=false)                            │ nack(requeue=false)
                 ▼                                               ▼
        ┌─────────────────────┐                         ┌─────────────────────────┐
        │  ticketing.retry    │                         │  notification.retry     │
        │  (fanout exchange)  │                         │  (fanout exchange)      │
        └────────┬────────────┘                         └────────┬────────────────┘
                 ▼                                               ▼
        ┌─────────────────────┐                         ┌─────────────────────────┐
        │  ticketing.events   │                         │  notification.events    │
        │  .retry             │                         │  .retry                 │
        │  (TTL 5s, then DLX  │                         │  (TTL 5s, then DLX      │
        │   back to main)     │                         │   back to main)         │
        └─────────────────────┘                         └─────────────────────────┘

        After MAX_DELIVERY_ATTEMPTS (3)                 After MAX_DELIVERY_ATTEMPTS (3)
        consumer publishes to:                          consumer publishes to:
        ┌─────────────────────┐                         ┌─────────────────────────┐
        │  ticketing.events   │                         │  notification.events    │
        │  .dlq               │                         │  .dlq                   │
        └─────────────────────┘                         └─────────────────────────┘
```

## Components

### Exchange: `core.events`

| Property | Value |
|----------|-------|
| Type | `topic` |
| Durable | Yes |

Core publishes every domain event here with a routing key following the pattern
`core.<entity>.<past-verb>`, for example `core.trip.cancelled` or
`core.disruption.created`.

### Consumer queues

| Queue | Bound to | Routing key | DLX |
|-------|----------|-------------|-----|
| `ticketing.events` | `core.events` | `core.#` | `ticketing.retry` |
| `notification.events` | `core.events` | `core.#` | `notification.retry` |

Both queues are **durable** and use `core.#` to receive every core domain event.
Each queue has its own dead-letter exchange so that nacked messages go to the
retry queue of that consumer only.

### Retry queues

| Queue | TTL | DLX (after TTL) |
|-------|-----|-----------------|
| `ticketing.events.retry` | 5 000 ms | default exchange → `ticketing.events` |
| `notification.events.retry` | 5 000 ms | default exchange → `notification.events` |

When a consumer cannot process a message it nacks with `requeue=False`. The main
queue's DLX routes it to the retry fanout exchange, which delivers it to the retry
queue. After the TTL expires the message is dead-lettered back to the main queue
via the default exchange and the queue name as routing key.

### Dead-letter queues

| Queue | Purpose |
|-------|---------|
| `ticketing.events.dlq` | Messages that failed after 3 delivery attempts |
| `notification.events.dlq` | Messages that failed after 3 delivery attempts |

The consumer inspects the `x-death` header count. When the count reaches
`MAX_DELIVERY_ATTEMPTS` (3) the consumer publishes the message to the DLQ
and acks the original. This avoids infinite retry loops.

## How events flow

1. **Core** writes the event to its `outbox_events` table in the same database
   transaction as the state change.
2. The **outbox publisher** reads pending events and publishes each to
   `core.events` with a routing key like `core.trip.cancelled` and
   `delivery_mode=Persistent`.
3. **RabbitMQ** routes the message to both `ticketing.events` and
   `notification.events` via the `core.#` binding.
4. Each **consumer** gets the message, processes it and acks. If processing
   fails, it nacks (requeue=false) and the message goes to the retry queue.
5. After the TTL the retry queue re-delivers to the main queue. The consumer
   checks `x-death` count and either retries or sends to the DLQ.

## Persistence

- All queues are **durable** — their definitions survive a broker restart.
- All messages are published with `delivery_mode=Persistent` — message content
  is written to disk.
- The broker state is stored in a **named Docker volume** (`rabbitmq-data`).
- The topology is declared in `broker/definitions.json` and loaded by RabbitMQ
  at first boot via `management.load_definitions` in `broker/rabbitmq.conf`.

## Inspecting the topology

### Management UI

Open http://localhost:15672 (user: `metro`, password: `metro_dev_password`).

- **Exchanges** tab → verify `core.events`, retry exchanges
- **Queues** tab → verify all 6 queues, their message counts, consumer counts
- Click a queue → see bindings, arguments (DLX, TTL), message rates

### CLI (inside the container)

```bash
# List exchanges
docker compose exec rabbitmq rabbitmqctl list_exchanges name type durable

# List queues with message counts
docker compose exec rabbitmq rabbitmqctl list_queues name messages consumers durable

# List bindings
docker compose exec rabbitmq rabbitmqctl list_bindings source_name destination_name routing_key

# Check a specific queue's arguments
docker compose exec rabbitmq rabbitmqctl list_queues name arguments --formatter json
```

### Dead-letter queue inspection

```bash
# Count messages in DLQs
docker compose exec rabbitmq rabbitmqctl list_queues name messages \
  | grep dlq

# Get messages from DLQ (without consuming them)
# Use the Management UI → Queues → ticketing.events.dlq → Get Message(s)
# Set "Ack Mode" to "Nack message requeue true" to peek without removing.
```

## Replaying dead-lettered messages

To replay messages from a DLQ back to the main queue:

1. Open the Management UI → Queues → `ticketing.events.dlq`
2. Click **Move messages** (or use the `rabbitmq_shovel` plugin)
3. Set destination exchange to `core.events` with the original routing key
4. Or use the `rabbitmqadmin` CLI:

```bash
# Publish DLQ messages back to the main exchange
docker compose exec rabbitmq rabbitmqadmin get queue=ticketing.events.dlq count=1 \
  | # parse and republish to core.events
```

For automated replay, consider the [Shovel plugin](https://www.rabbitmq.com/shovel.html).

## Configuration files

| File | Purpose |
|------|---------|
| [`broker/definitions.json`](../broker/definitions.json) | Declarative topology loaded by RabbitMQ on startup |
| [`broker/rabbitmq.conf`](../broker/rabbitmq.conf) | RabbitMQ configuration pointing to the definitions file |
| [`shared/platform_common/topology.py`](../shared/platform_common/topology.py) | Python constants for all queue/exchange names |
| [`docker-compose.yml`](../docker-compose.yml) | Mounts the config files and declares the rabbitmq service |
