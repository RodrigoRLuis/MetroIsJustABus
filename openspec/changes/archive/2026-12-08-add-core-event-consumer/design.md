# Design

## Context

See proposal.md (Why). The current state that shapes the approach:

- Core owns the broker topology. `core/messaging.py` declares the topic exchange `core.events.v1`, the durable
  queues `ticketing.core-events.v1` and `notification.core-events.v1`, and binds each queue to exactly the
  event types whose contract lists that consumer (`x-consumers` and `x-queues` in `contracts/events/`,
  `add-core-schema-and-contracts` TD-013). Messages are persistent (`delivery_mode` 2) and published with
  confirms. 19 event types reach notification: stop, line and schedule events, every trip event except
  `core.trip.scheduled`, the four disruption events, and `core.account.deleted`.
- Core declares that topology only when it first publishes. Core has its outbox table, and since #83 deleting
  an account appends `core.account.deleted` to it, but no relay publishes from it yet. In a deployed system
  the queue may not exist yet when notification starts, and no event arrives until core publishes.
- Every event uses the shared envelope (`core-event-v1.schema.json`: `event_id`, `event_type`,
  `event_version` 1, `occurred_at`, `producer`, `correlation_id`, `data`). The envelope schema forbids extra
  fields, and the data schemas allow them. `contracts/README.md` says that adding an optional field keeps the
  version and that consumers must ignore fields they do not know.
- Notification's migration `001_foundation` already has `processed_events (event_id, processed_at)`. The
  foundation left a stub `notification/consumer.py` that `tests/test_messaging.py` imports.
- `add-subscriptions-and-preferences` (#81) adds `subscriptions` and `notification_preferences`, and
  `add-notification-history` (#84) adds `notifications`. Neither is on `main` yet, so this branch starts from
  #84's branch. Changed while applying: #81 and #84 merged on 2026-12-08, and `main` is merged here. ADR-007
  decides that an account's subscriptions, preferences and notifications are deleted in one transaction on
  `core.account.deleted`.
- `platform_common` provides `db.connect` (2 s connect timeout, 150 ms statement timeout, `DependencyUnavailable`),
  `runtime.retry` (bounded retries of chosen errors with injectable sleep) and `runtime.configure_logging`
  (JSON lines with `component` and `correlation_id`).
- The `notification` compose service receives `RABBITMQ_URL` and waits for `rabbitmq` to be healthy, but its
  code never uses the broker.

## Goals / Non-Goals

**Goals:**

- A consumer that loses no event, applies none twice, ignores stale and malformed ones, and recovers by itself
  (issue #42 acceptance criteria).
- The account deletion that ADR-007, #81 and #84 assigned to this consumer.
- A clear place where #43 adds matching: the events this consumer accepts as fresh.

**Non-Goals:**

- Matching changes to subscribers, and how notification learns line, stop and trip relations (#43 and its ADR).
- Writing notifications and their retries (#44).
- Core's outbox relay, and `core.account.deleted` itself (core; #83 writes it to the outbox).
- Declaring a dead-letter queue, which is core's topology (TD-002, #75), metrics (no metrics stack exists yet),
  and purging `processed_events` (Data).

## Decisions

### TD-001: A separate worker process from the notification image

Serves: FR-NOT-05, NFR-AVL-01, NFR-AVL-04.

`python -m notification.worker` runs as the compose service `notification-worker`. It uses the same image as
the notification API, so both always run the same code and contracts, and the image tag is the commit. The
architecture already describes notification as "Flask + Python worker", so this needs no ADR.

- **A consumer thread inside the Flask process.** Rejected: the API and the consumer would fail and restart
  together. A broker problem would then reach the passenger API (NFR-AVL-01), and running several API
  processes would also run several hidden consumers.
- **A separate worker image.** Rejected: it would need a second build of the same code and dependencies, and
  the two images could drift.

### TD-002: Validate against the event contracts, ignore unknown fields, reject what fails

Serves: NFR-COM-03, NFR-SEC-08, NFR-COM-08.

The worker reads `contracts/events/` and `contracts/schemas/`, which the Dockerfile copies into the image. The
event types it accepts, and its queue name, are the ones whose contract lists `notification` in
`x-consumers` and `x-queues`. That is the same source core binds the queue from, so both sides cannot disagree.
A message is valid when it is a UTF-8 JSON object and, after dropping top-level keys outside the seven envelope
fields, it validates against `<event_type>-v1.schema.json` with format checks (`uuid`, `date-time`). Dropping
unknown envelope keys, and the data schemas' open objects, make the worker a tolerant reader, as
`contracts/README.md` asks. Only the v1 contract of each type is loaded, because v1 is the data the service
handles. Since #102, a breaking change adds `<event_type>-v2.schema.json` next to v1. That file neither
replaces the v1 contract nor makes v2 events valid: they are rejected until notification handles v2.

A message that fails is rejected with `basic_reject(requeue=False)` and logged at `ERROR` with the reason
(the failing JSON path and schema keyword, never the value) and the `event_id` when it has one. Core's
dead-letter policy (#75) then moves it to `notification.core-events.v1.dlq`, where it is kept for inspection,
and the next event is consumed.

- **Hand-written field checks.** Rejected: they would repeat the contracts and drift from them.
- **`platform_common.events.validate_event` from #102.** Rejected for the worker: its messages quote the
  failing value, which the logs must not hold (NFR-SEC-06), and it rejects envelope fields the contract does
  not define, which a tolerant reader ignores.
- **Accept every version whose contract lists notification.** Rejected: a v2 event would reach a service that
  reads v1 data, and one validator per type would let a v2 file replace v1 and reject every v1 event.
- **Strict validation, including unknown envelope fields.** Rejected: if core added an optional field and
  published before notification was redeployed, notification would reject valid events and lose them.
- **Requeue malformed messages.** Rejected: with one unacknowledged event at a time, the same message would
  come back at once and block the queue for good.
- **A dead-letter queue declared by notification.** Rejected: dead-lettering changes the queue's arguments or
  needs a broker policy, and both belong to core's topology. This was first deferred as a follow-up with the
  core owner, and #75 added it on core's side: a policy set through the Management API sends the queue's
  rejected messages to the `notification.dead-letter` exchange and its `.dlq` queue, without declaration
  arguments. The worker's plain durable declaration of the queue therefore stays compatible.

### TD-003: Acknowledge after commit, deduplicate in the same transaction

Serves: FR-NOT-05, NFR-COM-06.

The worker uses manual acknowledgement with `prefetch_count` 1. For each valid event it opens one database
transaction. In that transaction it first runs `INSERT INTO processed_events ... ON CONFLICT DO NOTHING
RETURNING event_id`. When no row comes back, the event is a duplicate and the transaction does nothing else.
Otherwise it applies the event's effect. It commits, and only then acknowledges. A crash before the commit
leaves nothing behind, and the broker delivers the event again. A crash after the commit and before the
acknowledgement makes the broker deliver it again, and the redelivery is then a duplicate. The result is
at-least-once delivery with an idempotent effect.

- **Acknowledge on receipt.** Rejected: an event would be lost when the worker fails before the commit.
- **Check `processed_events` first, insert later.** Rejected: two statements leave a window for a concurrent
  worker, and the existing `platform_common.inbox` works that way. One conditional insert is atomic.

### TD-004: Stale changes by the newest `occurred_at` per resource

Serves: NFR-REL-06, NFR-DAT-03.

A change is identified by its resource. The resource type is the second part of the event type (`line`,
`stop`, `trip`, `schedule`, `disruption`), and the id is the data's `<type>_id`, which every one of those
schemas requires. `latest_changes` keeps one row per resource with the newest `occurred_at` and its
`event_id`. One atomic statement decides staleness and moves the row forward:

```sql
INSERT INTO latest_changes (resource_type, resource_id, occurred_at, event_id) VALUES (...)
ON CONFLICT (resource_type, resource_id) DO UPDATE
  SET occurred_at = EXCLUDED.occurred_at, event_id = EXCLUDED.event_id
  WHERE latest_changes.occurred_at <= EXCLUDED.occurred_at
RETURNING event_id
```

When no row comes back, the event is stale: it stays in `processed_events` and has no other effect. An equal
`occurred_at` is not stale, because neither change is older. `timestamptz` compares instants, so an offset in
`occurred_at` or a daylight-saving change cannot reorder changes, and a trip's service day or past-midnight
times play no part. `core.account.deleted` has no row, because its effect is final and idempotent, and keeping
the id would retain a deleted account's identifier.

For a trip that was cancelled at 10:05 and delayed at 10:00, a delay that arrives late must not reach a
passenger after the cancellation. With this rule #43 only matches fresh events.

- **Leave staleness to #43.** Rejected: issue #42 requires it, and #43 would need the same rule.
- **Compute the newest change from `processed_events`.** Rejected: it would add resource and time columns to
  the deduplication table and need a scan per event.
- **Keep the newest change per event type.** Rejected: a late `core.trip.delayed` would not be stale after a
  `core.trip.cancelled` of the same trip.

### TD-005: Timeouts, bounded retries, then let the container restart

Serves: FR-NOT-05, NFR-COM-05, NFR-AVL-04.

The worker follows the notification delivery row of the project's timeout table: 2 s per attempt, retries
after 1, 2, 4 and 8 s, about 25 s in the worst case, inside NFR-PRF-03's 60 s.

- **Database.** Each attempt uses `db.connect` with its 2 s connect timeout and a 2 s statement timeout, which
  is a new optional argument with the 150 ms default unchanged. Attempts fail with `DependencyUnavailable` and
  are retried with `runtime.retry`. Waits use the broker connection's `sleep`, so heartbeats keep flowing. After
  the last failed attempt the worker sends `basic_nack(requeue=True)`, logs at `ERROR` and exits with status 1.
- **Broker.** Connecting retries `AMQPConnectionError` with the same delays, with a 2 s socket timeout per
  attempt. If the broker is still unreachable, the worker exits with status 1. A connection or channel lost
  while consuming is reopened the same way. The unacknowledged event comes back from the broker and TD-003
  handles it.
- **Any other error** while an event is processed (a bug, since the event passed its contract): `basic_nack
  (requeue=True)`, an `ERROR` log line with the `event_id`, and exit with status 1.
- **SIGTERM** (compose stop) ends the loop after the current event and closes the connection.

After an exit, compose's `restart: unless-stopped` starts the worker again with its own growing delay. The
event waits in the queue throughout.

- **Retry forever inside the process.** Rejected: invariant 11 asks for bounded retries with a defined failure
  behaviour. A worker that loops quietly also looks healthy to orchestration.
- **Drop an event after the retries.** Rejected: FR-NOT-05 forbids losing changes.
- **Reject the event after a bug, to keep the queue moving.** Rejected: that would lose a valid event. A bug
  stops the queue until a fix is deployed, the restarts and `ERROR` lines make it visible, and the event is then
  processed.

### TD-006: Account deletion in one transaction, without keeping the account id

Serves: FR-ACC-05, NFR-DAT-01, NFR-SEC-06.

`core.account.deleted` deletes from `subscriptions`, `notification_preferences` and `notifications` by
`account_id`, in the transaction that records the event (TD-003). A repeated event is a duplicate, and if it
were applied again it would find nothing, as ADR-007 notes. The log line gives counts per table and the
`event_id`, never the account id, and `processed_events` keeps only the event id. The 2 s statement timeout
(TD-005) covers a passenger with a long history. Each delete uses an index that starts with `account_id`.

- **One event per table, or deletes outside the processed record's transaction.** Rejected: a failure between
  them would leave part of the account's data behind, or record the event as done when it was not.

### TD-007: Worker health from a heartbeat file, and an API that does not wait for the broker

Serves: NFR-OBS-04, NFR-AVL-01, NFR-OBS-01, NFR-OBS-03.

The worker touches `/tmp/notification-worker-alive` on every wait for a message (at most every second) and
after every event, but not when it connects. A worker that restarts into the same failure therefore keeps its
old heartbeat. Its compose healthcheck passes only if the file changed in the last 15 s, and two failed checks
5 s apart, with no start period, mark it unhealthy. Docker resets the health status on every restart, and a run
that cannot reach its database ends after about 15 s, so a longer streak would never be reached. So the worker
is healthy only while it is connected and consuming. It turns unhealthy when it is stuck in retries or restarts
into the same failure, and CI's development deployment waits for it like every other healthcheck. At start the worker logs its version and
commit (`APP_VERSION`, `GIT_COMMIT`). Every outcome is one JSON line through `configure_logging`, with the
event's `correlation_id`, the event type and the `event_id`.

The `notification` API service loses `RABBITMQ_URL` and its `depends_on: rabbitmq`. It never used either, and
the dependency meant that a broker outage at deploy time kept the passenger API from starting.

- **A small HTTP server in the worker for `/health`.** Rejected: it adds a port and a server to a process
  whose only interface is the queue. A file check is enough for compose.
- **Report the worker's state through the API's `/health`.** Rejected: it would couple the two processes,
  which TD-001 separates.

### TD-008: Consume now, before matching exists

Serves: FR-NOT-05, NFR-COM-02.

Events other than `core.account.deleted` are validated, deduplicated, checked for staleness and acknowledged,
with no other effect. The service returns `accepted` for a fresh one, and #43 adds matching at that point.

- **Leave the queue unconsumed until #43.** Rejected: once core relays its outbox, the queue would grow without
  limit, account deletions would wait, and #43 would start by notifying passengers about a backlog of old
  changes.

### TD-009: Layering and reuse

Serves: NFR-MNT-02.

- `notification/events/contract.py`: loads the contracts and turns a message body into an `Event` or raises
  `MalformedEvent`. It has no broker and no database code.
- `notification/events/service.py`: the rules of TD-003, TD-004, TD-006 and TD-008 in one transaction per
  event, returning an outcome. It has no SQL and no broker code.
- `notification/events/repository.py`: the SQL.
- `notification/worker.py`: the broker adapter (connect, declare the durable queue, consume, acknowledge,
  retry, heartbeat, signals) and `main()`.
- Reused: `db.connect`, `runtime.retry`, `runtime.configure_logging`. The worker declares the same durable
  queue as core, with no arguments, so that it can start before core has published. It declares no bindings,
  because routing is core's (TD-013).
- `notification/consumer.py` and `ticketing/consumer.py` (foundation stubs) and `tests/test_messaging.py` stay
  unchanged in this change. For notification, the foundation requirement "Event contracts are validated at
  producer and consumer boundaries" is checked on the worker by its own tests (task 8.1), not on the stub.
  #107 tracks removing `notification/consumer.py` and rewriting the notification cases of
  `tests/test_messaging.py` against the worker, with the agreement of that file's authors. Whether
  `ticketing/consumer.py` stays is for the ticketing owner.

## Cross-component interactions

- **core → broker → notification (events, asynchronous).** Core must not wait for notification, and a
  notification outage must not stop core (NFR-COM-02, NFR-COM-04, NFR-AVL-01). Contracts: `contracts/events/`
  with the data schemas in `contracts/schemas/`. Timeouts and retries: TD-005. When notification is down, the
  durable queue keeps the persistent messages until the worker consumes them. Duplicates: TD-003. Out of
  order: TD-004. Consistency between core and notification is eventual: core's outbox writes the event in the
  same transaction as the change, and notification applies it at most once (NFR-COM-07). No new path is added.
- **web → notification (REST).** Unchanged. The API now starts and answers whether or not the broker is up.

## Data

Owner: notification. Migration `005_latest_changes` (with `005_latest_changes.rollback.sql`), additive.

- `latest_changes`: `resource_type` text with `CHECK` for `line`, `stop`, `trip`, `schedule`, `disruption`;
  `resource_id` UUID; `occurred_at` timestamptz; `event_id` UUID; all `NOT NULL`; primary key
  `(resource_type, resource_id)`. The application role gets its rights from `002`'s default privileges.
- `processed_events` (from `001`): now written by the worker.
- `subscriptions`, `notification_preferences`, `notifications`: rows deleted on `core.account.deleted`.

Compatibility: the previous release never touches `latest_changes`. Its `processed_events` and the other tables
are unchanged.

Lifecycle and retention (NFR-DAT-01):

- `processed_events`: one row per consumed event (a UUID and a timestamp), kept without a time limit. A
  duplicate can arrive long after the original, for example when core's relay republishes after a crash, so
  the record must outlast any redelivery. At this project's event volume the table stays small. A purge of old
  rows is the follow-up if it grows. It holds no personal data.
- `latest_changes`: one row per line, stop, trip, schedule and disruption that ever changed, updated in place
  and kept without a time limit. It is a consumer watermark, not history, and holds no personal data.
- Account deletion ends the retention of the account's subscriptions, preferences and notifications (ADR-007).

## Risks / Trade-offs

- [#81 and #84 are not merged] → The PR states the merge order (#81, #84, then this). This branch starts from
  #84's branch. Changed while applying: both merged on 2026-12-08 (`d54a1ca`, `b161d80`).
- [Core does not publish yet] → In a deployed system the worker idles until core relays its outbox, which
  already holds `core.account.deleted` since #83. Tests publish to the broker directly, and one test publishes
  through core's `EventPublisher`. The end-to-end check from a committed core change is deferred to core's
  relay.
- [A rejected message needs a person to look at it] → It is logged at `ERROR` with the reason and `event_id`,
  and core's dead-letter policy keeps it in `notification.core-events.v1.dlq` (TD-002). Nothing replays it:
  `docs/broker-topology.md` says how to inspect the queue before purging it.
- [A bug blocks the queue] → It is chosen over losing events (TD-005). The worker turns unhealthy and restarts,
  and the `ERROR` lines name the event.
- [A passenger can still write for up to 30 minutes after their account is deleted] → An access token cannot be
  revoked before it expires (ADR-005). A subscription created with it after the deletion was processed would
  stay. Follow-up with the core owner: refuse writes for deleted accounts, or delete again when the last token
  has expired.
- [The worker relies on core's queue declaration] → It declares the same durable queue without arguments. A
  later change to the queue's arguments must change both sides together. The core owner reviews this.
- [`processed_events` and `latest_changes` grow without a limit] → Their rows are small and hold no personal
  data. A purge is a follow-up if the volume grows.

## Migration Plan

1. Merge `add-subscriptions-and-preferences` (#81) and `add-notification-history` (#84) first, then this change.
   Changed while applying: #81 and #84 merged on 2026-12-08.
2. Deploy as usual: `notification-migrate` applies `005_latest_changes`, then `notification` and
   `notification-worker` start. The worker declares its queue and waits for events.
3. Rollback: redeploy the previous commit. Its compose file has no worker, so events wait in the durable queue
   (core's publishing is unaffected) until a release with the worker runs again. `latest_changes` stays and is
   ignored. `005_latest_changes.rollback.sql` drops it and is meant only for disposable databases.
