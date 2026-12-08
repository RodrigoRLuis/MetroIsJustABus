# Design

## Context

See proposal.md - Why. Current state, as found in the code:

- `core/outbox.py` writes `outbox_events` rows in the caller's transaction and can list rows with `published_at IS NULL`. No code reads them to publish, and nothing sets `published_at`. `outbox_events` has no index on unpublished rows.
- `core/messaging.py` (`EventPublisher`) publishes with `confirm_delivery()`, `mandatory=True` and `delivery_mode=2`. A broker return or a failed confirm raises from `basic_publish`. It sets `message_id` from the `PUBLISHER_MESSAGE_ID` environment variable, which nothing else uses, so every message carries the same or no id.
- `notification/worker.py` consumes with `prefetch_count=1`, acknowledges after the commit, rejects malformed events without requeue (they reach the DLQ through the `notification-dead-letter` policy), retries an unreachable database in-process (1, 2, 4, 8 s) and then requeues and exits. Any other exception requeues the event and exits, which is a crash loop for an event that always fails.
- `infra/rabbitmq/definitions.json` declares `ticketing.retry` / `notification.retry` fanout exchanges, each bound to its `.retry` queue. No policy gives those queues a TTL or a dead-letter target, so a message put there would stay forever.
- The consumer-side protections already exist and are tested in notification: deduplication on `event_id` in the same transaction as the effect (NFR-COM-06), and the stale-change guard on `occurred_at` (NFR-REL-06).
- Ticketing has no broker consumer (`ticketing/consumer.py` is not wired), which is out of scope (proposal).

## Goals / Non-Goals

**Goals:**

- Close the delivery chain from outbox to broker to consumer so that a committed event reaches notification at least once, with every retry on the path bounded and backed off.
- Keep every change to the broker additive (policies only), so existing `rabbitmq-data` volumes need no manual step.
- Make each failure path testable with injected sleep and time, without real waits.

**Non-Goals:**

- Exactly-once delivery or global ordering. Consumers keep handling duplicates and reordering.
- Outbox row cleanup or retention jobs; a core `/health` that depends on the dispatcher; a ticketing consumer.
- Redriving dead-lettered messages automatically. DLQ inspection and purge stay manual, as `docs/broker-topology.md` describes.

## Decisions

### TD-001: The outbox dispatcher runs as its own process in the core image

**Requirements:** NFR-REL-02, NFR-AVL-02, NFR-AVL-04, FR-NET-06, FR-DIS-06.

`python -m core.dispatcher` runs as the `core-dispatcher` Compose service. It uses the core image, `CORE_DATABASE_URL` (the `core_app` user, which already has `UPDATE` on `outbox_events`) and `RABBITMQ_URL`. It depends on `core-migrate` and `rabbitmq-definitions`, uses `restart: unless-stopped`, and has a heartbeat healthcheck: healthy while its heartbeat file changed in the last 15 s, touched on every poll. This is the same pattern as `notification-worker`. The heartbeat file and `healthy()` move from `notification/worker.py` into `platform_common`, so both processes share one implementation.

This is a new process inside the core component, not a new component or technology, so it needs no ADR. It adds no communication path: core still talks to the broker only.

Alternatives considered:
- Publish from the request handler right after the commit: rejected. A crash between the commit and the publish loses the event unless a sweeper exists anyway, and the request then waits on the broker, which breaks NFR-AVL-02.
- A background thread in the Flask process: rejected. It runs once per server worker process, and a broker problem could hang or kill the process that serves passengers. A separate container restarts on its own.
- PostgreSQL logical replication or CDC (Debezium): rejected as a new technology and component, too much for the project's needs.

### TD-002: Claim one row, publish, mark, commit, in occurred_at order

**Requirements:** NFR-REL-02, NFR-COM-06, NFR-DAT-03.

Each step is one transaction:

```
BEGIN
  SELECT ... FROM outbox_events WHERE published_at IS NULL
  ORDER BY occurred_at, event_id LIMIT 1 FOR UPDATE SKIP LOCKED
  -> EventPublisher.publish(event)                  (waits for the broker confirm)
  UPDATE outbox_events SET published_at = <injected UTC clock> WHERE event_id = ...
COMMIT
```

If publishing fails, the transaction rolls back and the row stays pending. The dispatcher stops the pass at the first failure, so it never publishes a later event before an earlier one that failed. `occurred_at` is `TIMESTAMPTZ`, so the order is by instant, and a change of clocks does not affect it.

`SKIP LOCKED` keeps two dispatchers safe during a deploy overlap: each claims a different row. Ordering is then only best effort, which consumers already accept. Publishing one row per transaction keeps the duplicate window to a single event: a crash between the confirm and the `COMMIT` republishes only that event, with the same `event_id`.

The dispatcher opens its connections with `core.database.connect` (2 s connect timeout, 150 ms statement timeout). Both statements use the new partial index, and `SKIP LOCKED` never waits on a lock.

Alternatives considered:
- Publish a batch and mark it in one commit: rejected. It is barely faster at this scale, and a crash repeats the whole batch.
- Mark as published before publishing: rejected, because it can lose an event.
- Keep publishing the rows after a failed one: rejected, because it reorders events for no gain while the broker is down.

### TD-003: Dispatcher timeouts and bounded backoff

**Requirements:** NFR-COM-05, NFR-AVL-04.

Broker parameters: `socket_timeout` 2 s, `connection_attempts` 1, `blocked_connection_timeout` 30 s (the values `notification/worker.py` uses). With pika's `BlockingConnection` and `confirm_delivery()`, these give the following bounds, and the spec states only these. A connection attempt takes at most 2 s. `basic_publish` returns only once the broker acks the message. It raises `NackError` on a nack, `UnroutableError` on a return, `ConnectionBlockedTimeout` when the broker keeps publishing blocked for 30 s (for example under a memory or disk alarm), and `StreamLostError` or another `AMQPConnectionError` when the connection drops while waiting.

There is no per-confirm deadline on a connection that stays open and unblocked. That case is a broker that accepts frames but never answers. The broker's AMQP heartbeat closes such a connection, and the publish then fails as a lost connection. A custom timer around `basic_publish` (`connection.call_later` with a callback that aborts the wait) was rejected. It would add a second timeout mechanism, which pika does not document for confirm waits and which would need its own tests, for a case the heartbeat already ends. A failed connection, publish, confirm or broker return (`AMQPError`, `UnroutableError`, `NackError`), or `DependencyUnavailable` from the database, goes through `platform_common.runtime.retry` with 5 attempts and delays of 1, 2, 4 and 8 s, about 25 s at worst. The project's timeout table gives this budget to notification delivery, and the dispatcher is the first hop of that path, so NFR-PRF-03's 60 s still holds. When the attempts run out, the dispatcher logs at error level with the `event_id` and exits 1, and Compose restarts it. While idle it polls every 1 s.

Every failure logs one JSON line with the `event_id`, the event type, the `correlation_id` and the error class. URLs are never logged. Sleep, clock and heartbeat path are injected, so tests do not wait.

An unroutable event (a missing binding) blocks publishing until the topology is fixed. This is deliberate and visible: the dispatcher's healthcheck fails and its error log names the event. Skipping the event would drop it silently, which TD-002 of `migrate-declarative-broker-topology` rejected.

### TD-004: Message identity on every published message

**Requirements:** NFR-COM-06, NFR-OBS-03.

`EventPublisher` sets `message_id = event_id`, `correlation_id = event correlation_id`, `content_type = application/json` and `delivery_mode = 2`, and it no longer reads `PUBLISHER_MESSAGE_ID`. Deduplication still uses the `event_id` in the body, which the contract defines. The AMQP properties are there for inspection and tracing in the broker, for example in the management UI or `rabbitmqctl`.

### TD-005: Consumer retry through the retry exchange, with a per-message delay and a retry-count header

**Requirements:** NFR-COM-05, NFR-COM-06, NFR-REL-06.

```
 notification.core-events.v1 --deliver--> worker
        ^                                   |
        |                     process fails (not DependencyUnavailable)
        |                                   |
        |          retry_count < 4 ---------+--------- retry_count = 4
        |               |                                   |
        |   publish copy to notification.retry       basic_reject(requeue=False)
        |   headers.retry_count = n+1                       |
        |   expiration = delays[n] ms                       v
        |   (confirm), then basic_ack(original)    notification.dead-letter --> .dlq
        |               |
        |               v
        |   notification.core-events.v1.retry
        |   policy notification-retry:
        |     message-ttl 8000 (ceiling)
        |     dead-letter-exchange ""            (default exchange)
        +---  dead-letter-routing-key notification.core-events.v1
```

- **Retry count**: an AMQP header `retry_count` (integer, missing means 0) on the copy. The body and the other properties (`message_id`, `correlation_id`, `delivery_mode = 2`) are copied unchanged. The event envelope does not change, so no contract changes. RabbitMQ's own `x-death` count was rejected: the broker owns it, and RabbitMQ 4 does not let a client-published copy carry it forward, while a header of our own is simple to set and test.
- **Delays**: 1, 2, 4 and 8 s for the 1st to 4th retry. These reuse the worker's `BACKOFF_SECONDS` and the project's notification-delivery row, so 5 attempts in total, and it stays within NFR-PRF-03. The delays are a `Worker` constructor parameter, so the integration tests can pass millisecond delays.
- **Single retry queue, per-message `expiration`**: RabbitMQ expires messages only at the head of a queue, so a short delay can wait behind a longer one. A message waits until the messages ahead of it expire. Each of those expires within 8 s of being enqueued, and each was enqueued before it, so no message waits more than 8 s. The `message-ttl` 8000 in the policy enforces that ceiling for a message that has no expiration.
- **Back to the primary queue only**: the retry queue's policy dead-letters through the default exchange `""`, with the primary queue's name as the routing key. Dead-lettering back through `core.events.v1` with the event's own routing key was rejected: `core.trip.*` would then fan out to ticketing again.
- **Order of operations**: publish the copy with confirms, then `basic_ack` the original. If the worker crashes in between, the event exists twice, and `event_id` deduplication applies it at most once. If the copy is not confirmed, the worker nacks the original with requeue and treats it as a lost broker connection: it reconnects with its bounded retries and exits after them.
- **Topology**: `definitions.json` adds `ticketing-retry` and `notification-retry` policies. The ticketing policy costs nothing and keeps the topology the same for both consumers, ready for ticketing's future consumer. Its retry queue stays empty until that consumer exists. Policies do not change queue arguments, so existing volumes need no recreation: the same approach the dead-letter policies used.

Alternatives considered:
- Quorum queues with `delivery-limit`: rejected. The queue type cannot be set by a policy, so the queues would have to be recreated on existing volumes; redelivery is immediate (no backoff); and the `.retry` queues would stay unused.
- `basic_nack(requeue=True)` with an in-memory counter: rejected. The count is lost on restart, and redelivery is immediate, which blocks the queue.
- One retry queue per delay (4 queues): rejected. It doubles the topology to remove a delay variation that is already bounded at 8 s.

### TD-006: Classify failures before choosing a path

**Requirements:** NFR-COM-05, NFR-AVL-04, NFR-SEC-08.

| Failure | Path | Why |
|---|---|---|
| Malformed or unsupported event | `basic_reject(requeue=False)` to DLQ at once (unchanged) | retrying cannot fix it |
| `db.DependencyUnavailable` after the in-process 1, 2, 4, 8 s retries | `basic_nack(requeue=True)` and exit 1 (unchanged) | an outage affects every event; using the retry path would push the whole backlog into the DLQ in about 15 s |
| Any other exception | retry copy (TD-005), or the DLQ after the 4th retry; keep consuming | the failure is specific to this event, so it must not block the queue |
| Retry copy not confirmed or broker error | `basic_nack(requeue=True)` and broker-reconnect path | no copy exists, so the original must stay |

The existing test `test_nfr_com_05_unexpected_error_requeues_and_exits` asserts the behaviour this change replaces. It is rewritten for the retry path, and that is recorded in `review.md`.

### TD-007: Test strategy without real waiting

**Requirements:** NFR-TST-02, NFR-TST-04, NFR-TST-06.

- Unit (fakes, injected sleep and clock): dispatcher order, mark after the confirm, rollback on a broker return or nack, backoff then exit, restart duplicate; worker retry header and expiration, ack after the confirmed copy, DLQ at count 4, unconfirmed copy, DB outage leaves the retry queue untouched; `EventPublisher` properties.
- Integration (real PostgreSQL and RabbitMQ, `integration` marker, CI without skip): dispatcher publishes a committed outbox row and marks it; the dispatcher leaves the row pending when the binding is missing; the retry policy returns a message only to its own primary queue; a message without an expiration returns within the ceiling. Waiting on the broker uses `channel.consume(inactivity_timeout=...)` with a bounded deadline, never `sleep`.
- End to end (`tests/integration/test_core_to_notification_events.py`): outbox row, then dispatcher, then broker, then worker, then committed notification; republishing the same outbox row yields one effect; a forced first failure retried behind a newer change for the same trip is recorded as stale.
- The broker-restart scenario for the retry queue extends the existing opt-in restart test (`RABBITMQ_TEST_COMPOSE_PROJECT`).

### TD-008: Partial index for unpublished rows; outbox lifecycle

**Requirements:** NFR-REL-02, NFR-DAT-01, NFR-DEP-08.

Migration `core/migrations/009_outbox_dispatch.sql`: `CREATE INDEX outbox_events_unpublished ON outbox_events (occurred_at, event_id) WHERE published_at IS NULL;`, with `009_outbox_dispatch.rollback.sql` dropping it. It is additive, so the previous release runs unchanged against it. Owner: core.

Lifecycle: a row is pending from the commit until the confirm, and published after that. Published rows are kept as the record of what core emitted and when (`published_at`). This change adds no deletion job; at the project's volume the table stays small. Cleanup of published rows is a follow-up, recorded as DEFERRED in `review.md`.

### Cross-component interactions

- **Core to RabbitMQ (dispatcher)**: asynchronous AMQP publish. It is asynchronous because consumers must not block core's writes (NFR-COM-04, NFR-AVL-02). Contract: `contracts/events/*.schema.json`. Per attempt: 2 s to connect; the publish waits for the broker's confirm and fails on a nack, a return, a lost connection or 30 s blocked; retries after 1, 2, 4 and 8 s, then exit and restart. If the broker is down, events wait in the outbox and the API is unaffected. Duplicates: a restart between the confirm and the mark republishes with the same `event_id`. Consistency: the transactional outbox (NFR-COM-07).
- **RabbitMQ to notification (worker)**: asynchronous AMQP consume, manual acknowledgement after the commit. Per attempt: 2 s database statement timeout; in-process database retries 1, 2, 4, 8 s; broker-level retries 1, 2, 4, 8 s for event-specific failures, then the DLQ. If the database is down, the event is requeued and the worker exits; if the broker is down, the worker reconnects with backoff, then exits. Duplicates: `event_id` processed record in the same transaction. Reordering: `occurred_at` stale guard.
- No synchronous call is added, and no new path: the paths stay core to broker to notification and ticketing.

## Risks / Trade-offs

- [A copy republished after a crash may reach the DLQ twice] → The DLQ is reviewed by hand, and the duplicates share an `event_id`. This is documented in `docs/broker-topology.md`.
- [An unroutable or invalid outbox row stops all publishing behind it] → This is deliberate (TD-003): the dispatcher's health and error log make it visible. The recovery steps (fix the definitions and rerun `rabbitmq-definitions`) are documented.
- [Retry delay can stretch up to 8 s behind longer delays] → It is bounded (TD-005), and the worst-case retry path stays under NFR-PRF-03.
- [Two dispatchers during a deploy reorder events slightly] → Consumers already tolerate reordering (stale guard). `SKIP LOCKED` prevents a double claim.
- [Behaviour change for processing failures] → Notification events that used to block the queue now end in the DLQ after about 15 s of retries. Operators must watch the DLQ. Its inspection is already documented.
- [`outbox_events` grows without cleanup] → Small at the project's scale. Cleanup is a deferred follow-up (TD-008).

## Migration Plan

1. Deploy migration 009, run by `core-migrate` as part of the normal startup (ADR-004).
2. Deploy `definitions.json` with the two retry policies; the existing `rabbitmq-definitions` step loads them idempotently. Existing queues and messages are untouched.
3. Deploy the new `core` and `notification` images and start `core-dispatcher`. On its first run it publishes every row that has been pending since the outbox was introduced. Consumers process them; old changes may be recorded as stale, and any duplicates are deduplicated. If a backlog of historic notifications would be unwelcome, an operator can mark the existing rows published before starting the dispatcher:
   `UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL;` (a documented, optional step).
4. Rollback: stop `core-dispatcher` and redeploy the previous `core` and `notification` images. Pending rows stay in the outbox, and published ones stay marked. The retry policies are harmless to the previous worker, which never publishes to `notification.retry`. Messages already in a retry queue still return to the primary queue. Keep the index; it can be dropped with the rollback script if needed. Never delete the broker volume.
