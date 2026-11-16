# Design

## Context

See `proposal.md` for motivation. What exists today in `notification/`: a Flask app with `/health`
and `/version` from `platform_common.runtime`, a `processed_events` table, and an `EventConsumer`
stub that is not connected to a broker. There is no JWT code anywhere in the repository, no
migration runner, and core does not publish any event yet.

Constraints that shape the design:

- Notification never calls core and never reads its database (ADR-001). Everything it knows about
  the network arrives in events.
- The in-flight `add-message-broker` change (branch `feat/add-message-broker-amilcar`, not merged)
  renames the queue to `notification.core.events.v1`, declares it with dead-letter arguments in
  `infra/rabbitmq/definitions.json`, and adds per-event schemas. `main` still declares
  `notification.core-events.v1` from the publisher. This design must work with both.
- Milestone 2 is 2026-11-17, so the design favours few moving parts.

Three open decisions from the project context were put to the team member who owns this issue on
2026-11-15 and are recorded as ADR-003 and ADR-004 with status Proposed, to be confirmed by the
core owner in the pull request.

## Goals / Non-Goals

**Goals:**

- A passenger can subscribe, set preferences and read notifications through REST.
- An event published to `core.events.v1` becomes at most one notification per passenger and
  channel, survives restarts of the worker, the database and the broker, and is delivered within
  NFR-PRF-03 under nominal conditions.
- Every behaviour is testable without real clocks or sleeps.

**Non-Goals:**

- Email, push or any channel that needs contact data (ADR-004).
- Time-window restrictions (FR-SUB-04).
- Web screens, and event production in core.
- A local copy of the network in notification.
- Central metrics and dashboards (NFR-OBS-02), which wait for the observability decision.

## Decisions

### TD-001: Relations for matching are carried in core events

**Serves:** FR-NOT-01, NFR-ARC-04. **ADR:** `docs/adr/004-notification-data-and-channels.md`.

Notification reads entity references from the event's `data` by a naming convention, not per event
type: `line_id`, `stop_id`, `trip_id` (one UUID) and `line_ids`, `stop_ids`, `trip_ids` (arrays).
The union of those references is matched against `subscriptions (target_type, target_id)`. An
indirect match is therefore just a reference to a related entity: a trip cancellation that also
names its `line_id` and `stop_ids` reaches line and stop subscribers. Core, which owns the
relations, decides what a change affects.

Alternatives rejected:

- Local read model of lines, stops and trips fed by events (as ticketing does for trips): needs
  network events core does not publish yet, a backfill path notification is not allowed to have,
  and several more tables. Too much for what matching needs.
- Relations stored with the subscription when the passenger subscribes: goes stale when the
  network changes, and trusts the client for data core owns.
- A handler per event type: every new core event would need a notification release. The convention
  lets core add an event and have it notified with no change here.

### TD-002: Event categories are derived from the event type

**Serves:** FR-SUB-03, FR-NOT-01.

`core.disruption.*` and `core.trip.cancelled` are category `disruption` (a cancellation is a kind
of disruption in the domain language). Any other `core.line.*`, `core.stop.*`, `core.schedule.*`
or `core.trip.*` is `network_change`. Every other event type is not a relevant change: it is
recorded as processed and produces nothing. Preferences store the categories a passenger wants.

Alternative rejected: preferences per raw event type. The list would change with every core event
and the passenger would have to understand internal names.

### TD-003: One database transaction per event, acknowledged after commit

**Serves:** FR-NOT-03, FR-NOT-05, NFR-REL-01, NFR-COM-06, NFR-COM-07.

Processing an event is a single transaction: insert `event_id` into `processed_events` (stop if it
was already there), check staleness (TD-004), find matching accounts, apply preferences, insert
the notification rows. The worker sends `basic_ack` only after commit. A crash before commit
leaves nothing behind and the broker redelivers; a crash after commit and before the ack causes a
redelivery that the `processed_events` primary key turns into a no-op. Uniqueness is also enforced
on `notifications (account_id, event_id, channel)`, so two workers racing on one event cannot
create two notifications: one of them fails on the primary key of `processed_events` and rolls
back.

A message that is not valid JSON or lacks an envelope field can never succeed, so it is rejected
with `requeue=false` (dead-lettered where the topology provides for it). Any other failure leaves
the message unacknowledged, drops the connection and reconnects with backoff.

Alternative rejected: check `processed_events` first and record it after processing (the existing
`EventConsumer` stub). It has a window in which two deliveries both pass the check.

### TD-004: Stale updates are detected per subject

**Serves:** NFR-REL-06.

The subject of an event is `<entity>:<id>`, where `<entity>` is the middle segment of the event
type and `<id>` is `data.<entity>_id`. Table `event_subjects` keeps the latest `occurred_at`
processed per subject, updated with a conditional upsert in the event transaction. An event older
than the stored instant is stale: processed, not notified. Events without a subject id are never
stale.

Alternative rejected: ignore ordering. A passenger could be told a disruption is active after
being told it is resolved.

### TD-005: The notifications table is the delivery queue

**Serves:** FR-NOT-04, FR-NOT-03, NFR-COM-05, NFR-DAT-03.

A notification row is created `pending` with `next_attempt_at = now`. The worker repeatedly claims
due rows with `FOR UPDATE SKIP LOCKED`, calls the channel with a 2 s timeout, and records the
outcome in the same transaction: `delivered`, or `attempts + 1` and `next_attempt_at` moved by the
backoff table (1, 2, 4, 8 s), or `failed` after the fifth attempt. Worst case is about 25 s, inside
NFR-PRF-03. All instants are UTC and come from an injected clock, so daylight saving and midnight
have no effect on intervals.

Row locks make two workers skip each other's rows, and a crash rolls the claim back, so the row is
still `pending` on restart.

Alternatives rejected:

- Deliver inside the event transaction: a slow or failing channel would block event consumption
  and force redelivery of the whole event.
- A second RabbitMQ queue for deliveries: more topology and a second dedup problem, for no gain
  while the database already holds the state that must be recorded anyway.

### TD-006: One channel now, behind a channel interface

**Serves:** FR-NOT-02. **ADR:** `docs/adr/004-notification-data-and-channels.md`.

A channel is an object with a name and `deliver(notification, timeout)`. This change registers
`in_app` only: the notification is the stored record the web app reads, so delivering it has no
remote call and cannot fail on its own. The retry path is exercised in tests with a failing
channel. Notification stores the event's `data` and type, not rendered text; the web app renders
it from its translation files.

A future channel with an external effect must pass `notification_id` as its `Idempotency-Key`,
because a crash after sending and before commit would otherwise send twice. That is recorded in
ADR-004 as a condition for adding one.

Alternative rejected: email now. It needs passenger contact data that core owns (FR-ACC-03) and
does not publish yet, plus a mail server container.

### TD-007: One worker process, deployed as a second service of the same image

**Serves:** FR-NOT-05, NFR-AVL-01, NFR-AVL-04.

`notification.worker` runs one loop: consume with a 1 s inactivity timeout, and run a delivery
pass on every tick. If the broker is unreachable it keeps running delivery passes and retries the
connection with backoff (1, 2, 4, 8 s, then every 8 s). It is deployed as compose service
`notification-worker`, built from the notification image with a different command, so the REST API
stays up when the broker or the worker is down and each can restart independently. This is still
one component and one image; the architecture's four application components are unchanged.

Alternative rejected: a background thread inside the Flask process. A broker failure could take
the API down with it, and the Flask reloader or several API processes would start several
consumers by accident.

### TD-008: JWT verified in the service with HS256 and a shared secret

**Serves:** NFR-SEC-01. **ADR:** `docs/adr/003-jwt-verification.md`.

Every `/api/v1` handler requires `Authorization: Bearer <jwt>`, verified with PyJWT against
`JWT_SECRET`, accepting only `HS256` and requiring `exp`, `sub` (the account UUID) and `role`.
The account id always comes from `sub`, never from the request. Role must be `passenger`.

Alternatives rejected: RS256 with a public key (better isolation, but core must generate and
distribute keys and there is no accounts code yet; ADR-003 keeps it as the upgrade path), and
hand-written HMAC verification (security code we would have to maintain and defend).

### TD-009: Versioned migrations applied at startup

**Serves:** NFR-DEP-08, NFR-DAT-01.

`notification.migrate` applies `migrations/*.sql` in file-name order, records each in
`schema_migrations`, and holds a PostgreSQL advisory lock so the API and the worker starting
together do not race. Both compose services run it before their main process.
`002_notification_service.sql` is additive, so the previous release keeps working against the
migrated database.

Alternative rejected: a migration framework (Alembic). There is no ORM in the project and plain
SQL files are already the convention.

### TD-010: Handler, service, repository; tests run against both repositories

**Serves:** NFR-TST-01, NFR-TST-02.

Handlers validate input and map errors; services hold the rules and take a clock; the repository
is the only place with SQL. Tests use an in-memory repository with the same interface so they run
anywhere, and the same test suite runs again against PostgreSQL when
`NOTIFICATION_TEST_DATABASE_URL` is set (CI sets it). Broker tests run when `RABBITMQ_TEST_URL` is
set, the variable the `add-message-broker` tests already use.

### TD-011: The worker adopts whatever queue topology exists

**Serves:** FR-NOT-05, NFR-COM-08.

The queue name comes from `NOTIFICATION_EVENTS_QUEUE` (default `notification.core-events.v1`, the
name on `main`). The worker first declares the queue passively; only if it does not exist does it
declare exchange `core.events.v1`, a durable queue and a `core.#` binding. So it never conflicts
with queue arguments declared by `definitions.json` once `add-message-broker` merges; at that
point only the default queue name changes.

## Cross-component interactions

| Interaction | Mode and why | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| core -> broker -> notification | Asynchronous: core must not wait for or depend on notification (NFR-AVL-01) | `contracts/events/notification-consumed-event-v1.schema.json` (fields notification reads), envelope in `core-event-v1.schema.json` | Consumer ack after commit; reconnect backoff 1, 2, 4, 8 s then 8 s | Events stay in the durable queue; delivery passes and the API continue | `processed_events` primary key in the event transaction | Single local transaction per event; no distributed transaction |
| web -> notification | Synchronous REST: the passenger needs the answer now | `contracts/openapi/notification-v1.yaml` | Web applies the consultation budget (200 ms, 1 retry) | Web shows the feature as unavailable; nothing else is affected | Unique constraint on subscription target returns 409; `PUT` preferences is idempotent | Single local transaction per request |
| notification -> PostgreSQL | Synchronous | Own schema | Connect timeout 2 s, no retry inside a request | API answers 503 `DEPENDENCY_UNAVAILABLE`; worker retries on the next tick | Not applicable | Transactions |

## Data

Owner of everything below: notification. Migration: `002_notification_service.sql`, additive.

| Table | Content | Lifecycle and retention (NFR-DAT-01) |
|---|---|---|
| `subscriptions` | `subscription_id`, `account_id`, `target_type`, `target_id`, `active`, timestamps; unique `(account_id, target_type, target_id)` | Lives until the passenger removes it; removal deletes the row |
| `notification_preferences` | `account_id`, `channels`, `event_categories`, `updated_at` | One row per account, replaced on update |
| `notifications` | `notification_id`, `account_id`, `event_id`, `event_type`, `category`, `data`, `channel`, `status`, `attempts`, `next_attempt_at`, `last_error`, `occurred_at`, `created_at`, `delivered_at`; unique `(account_id, event_id, channel)` | History (FR-HIS-01): never updated after reaching `delivered` or `failed`, never deleted in this release |
| `event_subjects` | `subject_key`, `last_occurred_at` | Operational; kept while the subject can still change |
| `processed_events` (existing) | `event_id`, `processed_at` | Kept for deduplication; cleanup policy before production, as recorded in the foundation design |
| `schema_migrations` | `version`, `applied_at` | Permanent |

`account_id` is the only personal data stored, and it is an opaque UUID. Deleting an account's
notification data (FR-ACC-05, Could) needs an account-deleted event from core and is not part of
this change.

## Risks / Trade-offs

- [Core events do not carry the related entities] -> matching degrades to direct matches only,
  never to an error. The consumed-event contract and ADR-004 state what core must send; the core
  owner approves it in the pull request.
- [`add-message-broker` merges with a different queue name and schemas] -> TD-011 makes the worker
  topology-agnostic; follow-up to change the default queue name and reconcile the schemas.
- [HS256 secret shared by all services] -> any service that can verify can also forge. Accepted
  for now in ADR-003, with RS256 as the upgrade path.
- [`in_app` delivery cannot fail, so retries are exercised only by tests] -> accepted; the path is
  the one a real channel will use.
- [Polling adds up to 1 s of latency] -> well inside the 60 s target.
- [New connection per request, no pool] -> fine at project load; a pool can be added behind the
  repository factory without touching handlers.
- [Worker has no HTTP health endpoint] -> it logs every connection state change; a heartbeat is a
  follow-up with the observability decision.

## Migration Plan

1. Deploy the notification image. Its start command applies `002_notification_service.sql`.
2. Start `notification-worker`. It adopts or declares the queue and begins consuming.
3. Inject `JWT_SECRET` into the notification service in every environment.

Rollback: redeploy the previous image tag. The migration is additive and the previous release
ignores the new tables, so no down-migration is needed. Events published while the worker is
stopped wait in the durable queue. To remove the data entirely, drop the four new tables.
