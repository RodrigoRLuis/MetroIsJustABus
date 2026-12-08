# Proposal

## Why

Core writes every committed change to `outbox_events`, but nothing ever publishes those rows. `EventPublisher` has publisher confirms and `mandatory=True`, and no code calls it. So in a running deployment no core event reaches the broker, and notification never sees a change. On the consumer side, the notification worker requeues a valid event whose processing fails and then exits. The restarted worker gets the same event first and fails again, so that event blocks its queue forever. The `.retry` queues from the declarative topology exist but nothing uses them. This change closes both gaps and defines the end-to-end delivery guarantee: at-least-once, possibly out of order, with retries bounded on both sides.

Requirements: NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-REL-06 (Should), NFR-REL-02 (Must), FR-NET-06 (Must), FR-DIS-06 (Must)

## What Changes

- **Core outbox dispatcher**: a new `core-dispatcher` process (`python -m core.dispatcher`, same core image, its own Compose service). It reads unpublished `outbox_events` rows in `occurred_at` order and publishes each one as a persistent message with publisher confirms and `mandatory=True`. It sets `published_at` only after the broker confirms. When the broker is down, rejects or returns a message, or the confirm fails, the row stays pending and the dispatcher retries with bounded backoff. It exits non-zero when its retries run out, so the container restarts. The core API does not depend on the dispatcher or on the broker.
- **Publisher message properties**: `EventPublisher` sets the AMQP `message_id` to the event's `event_id` and passes the `correlation_id`. Today `message_id` comes from an environment variable.
- **Bounded consumer retry with backoff**: when the notification worker fails to process a valid event for any reason other than its database being unavailable, it republishes the event to `notification.retry` with a retry count and a delay of 1, 2, 4 or 8 s, then acknowledges the original. After the fourth retry fails, it rejects the event without requeue, so the event reaches `notification.core-events.v1.dlq`, and it keeps consuming. **BREAKING** (behaviour): the worker no longer requeues such an event and exits.
- **Retry routing in the declarative topology**: `infra/rabbitmq/definitions.json` gets a policy for each consumer's retry queue. The policy dead-letters an expired message through the default exchange back to that consumer's primary queue only (never back through `core.events.v1`), and its `message-ttl` caps every delay at 8 s. Policies only, so no queue is redeclared or recreated.
- **Unchanged on purpose**: when the database is unavailable, the worker still retries in-process, requeues and exits, so an outage does not use up the retry budget of every queued event. Malformed events still go straight to the dead-letter queue.
- **Delivery guarantees documented**: `docs/broker-topology.md` describes the chain from outbox to confirm to queue to acknowledgement: what is at-least-once, where duplicates and reordering come from (dispatcher restart after a confirm, redelivery after a lost acknowledgement, retry delays), and what every consumer must do (deduplicate on `event_id`, ignore stale `occurred_at`, acknowledge only after commit). That text is the contract ticketing must follow when its consumer is built.
- **Tests**: unit and real-broker integration tests for the publisher confirm, the dispatcher's failure handling, consumer failure, the retry cycle, dead-lettering after the limit, and duplicate and out-of-order deliveries caused by retries.

Out of scope: a ticketing broker consumer (`ticketing.core-events.v1` stays unconsumed; ticketing keeps filling `trip_read_model` by backfill), outbox row retention and cleanup, and a readiness probe that couples core's `/health` to the dispatcher.

## Capabilities

### New Capabilities

<!-- None -->

### Modified Capabilities

- `platform-foundation`: adds the outbox dispatcher (publish after commit, mark published only after the confirm, bounded retry), consumer-specific retry routing in the broker topology, and a stated end-to-end delivery guarantee; `Per-consumer event routing` gains the `message_id`/`correlation_id` publisher properties.
- `notifications`: the consumption requirement gains a bounded retry with backoff through the retry queue and dead-lettering after the last retry, replacing requeue-and-exit for processing failures.

## Impact

- **Owning components**: `core` owns the dispatcher and publisher (`platform-foundation`); `notification` owns the worker retry (`notifications`); `infra` owns the broker topology.
- **Code**: new `core/dispatcher.py`; `core/outbox.py` (claim pending rows, mark published); `core/messaging.py` (message properties); `notification/worker.py` (retry and dead-letter path).
- **Contracts**: no change to `contracts/events/*.schema.json`. The event body is unchanged; the retry count travels as an AMQP header, not in the envelope.
- **Events**: every catalogued `core.*` event now reaches the broker in a running deployment. Consumers may see a duplicate after a dispatcher restart, and they may see an event later than one that occurred after it, after a retry.
- **Migrations**: new `core/migrations/` step adding a partial index on unpublished `outbox_events` rows (additive, compatible with the previous release).
- **Broker topology**: `infra/rabbitmq/definitions.json` gets a retry-queue policy for each consumer; it is loaded by the existing `rabbitmq-definitions` step.
- **Deployment configuration**: `docker-compose.yml` gets a new `core-dispatcher` service (depends on `core-migrate` and `rabbitmq-definitions`, restart `unless-stopped`, heartbeat healthcheck). `.env.example` needs no new variable: the dispatcher uses `CORE_DATABASE_URL` and `RABBITMQ_URL`. CI and `make test-integration` run the new integration tests against their existing PostgreSQL and RabbitMQ.
- **Tests**: unit tests in `core/tests/` and `notification/tests/test_worker.py` (the existing requeue-and-exit test is replaced); integration tests in `core/tests/integration/`, `notification/tests/integration/test_event_worker.py` and `tests/integration/test_core_to_notification_events.py`; topology contract test in `tests/test_broker_topology.py`.
- **Documentation**: `docs/broker-topology.md` (delivery guarantees, retry cycle, DLQ inspection), `docs/notification.md` (worker failure handling).
- **Related issues**: delivers #65 and the outbox-publishing part of #54 (FEAT-CORE-07).
