# Notification Service

Owner of subscriptions, notification preferences, matching, delivery and notification history
(FR-SUB, FR-NOT). Specs: `openspec/specs/subscriptions` and `openspec/specs/notifications` once
the `add-notification-service` change is archived. Decisions: ADR-003 (JWT) and ADR-004 (matching
data and channels).

## Processes

One image, two compose services:

| Service | Command | Needs |
|---|---|---|
| `notification` | `python -m notification.app` | notification database, `JWT_SECRET` |
| `notification-worker` | `python -m notification.worker` | notification database, RabbitMQ |

Both run `python -m notification.migrate` first. It applies `notification/migrations/*.sql` in
file-name order, once each, and records them in `schema_migrations`.

The API does not need the broker and the worker does not serve HTTP, so either can be down without
affecting the other, and neither affects core or ticketing.

## Configuration

| Variable | Used by | Meaning |
|---|---|---|
| `NOTIFICATION_DATABASE_URL` | both | PostgreSQL connection string |
| `JWT_SECRET` | API | HS256 secret shared by the backends (ADR-003). Injected at deployment |
| `RABBITMQ_URL` | worker | AMQP connection string |
| `NOTIFICATION_EVENTS_QUEUE` | worker | Queue to consume. Default `notification.core-events.v1` |

## REST API

Contract: `contracts/openapi/notification-v1.yaml`. Every `/api/v1` call needs
`Authorization: Bearer <jwt>` with role `passenger`, and acts on the account in the token's `sub`.

| Method and path | Purpose |
|---|---|
| `POST /api/v1/subscriptions` | Subscribe to a `line`, `stop` or `trip` |
| `GET /api/v1/subscriptions` | List own subscriptions |
| `PATCH /api/v1/subscriptions/{subscription_id}` | Change the target or pause/resume (`active`) |
| `DELETE /api/v1/subscriptions/{subscription_id}` | Remove a subscription |
| `GET /api/v1/notification-preferences` | Read preferences (defaults if never set) |
| `PUT /api/v1/notification-preferences` | Replace preferences |
| `GET /api/v1/notifications?limit=&offset=` | Notification history, newest first |
| `GET /api/v1/notifications/{notification_id}` | One notification and its delivery status |

Error codes: `VALIDATION_ERROR` (400), `UNAUTHENTICATED` (401), `FORBIDDEN` (403),
`SUBSCRIPTION_NOT_FOUND` and `NOTIFICATION_NOT_FOUND` (404), `SUBSCRIPTION_EXISTS` (409),
`DEPENDENCY_UNAVAILABLE` (503).

A notification carries the core event's `event_type`, `category` and `data`, not rendered text.
The web app renders it from its translation files.

## What core events must carry

Contract: `contracts/events/notification-consumed-event-v1.schema.json`.

- The standard envelope.
- In `data`, every affected entity: `line_id`, `stop_id`, `trip_id` and/or `line_ids`, `stop_ids`,
  `trip_ids`. Notification matches these against subscriptions and never asks core for more. An
  event that names only a trip reaches only that trip's subscribers.
- For stale-update detection, the id of the entity the event is about, named after the middle
  segment of the event type (`core.disruption.changed` carries `disruption_id`).

Categories: `core.disruption.*` and `core.trip.cancelled` are `disruption`; other `core.line.*`,
`core.stop.*`, `core.schedule.*` and `core.trip.*` are `network_change`. Other events are recorded
and ignored.

## How an event becomes a notification

1. The worker takes a message from the queue. A message that is not a valid envelope is rejected
   without requeue and logged without its body.
2. In one database transaction: record `event_id` (stop if already recorded), drop it if a newer
   event about the same subject was already processed, find the accounts with a matching active
   subscription, apply their preferences, insert one `pending` notification per account and
   channel.
3. Commit, then acknowledge. Any failure before the commit leaves the message unacknowledged and
   the broker redelivers it.
4. The delivery pass, at least once a second, delivers due notifications one transaction each:
   `delivered`, or retried after 1, 2, 4 and 8 s, or `failed` after the fourth retry.

## Operating it

Start and watch the worker:

```text
docker compose --env-file .env.example up --build -d
docker compose --env-file .env.example logs -f notification-worker
```

The worker logs `consuming <queue>` when connected, one line per processed event, and
`event consumption interrupted: <error>` when it loses the broker or the database. It then
reconnects by itself, waiting 1, 2, 4, then 8 s between attempts.

Mint a development token (uses `JWT_SECRET` from `.env.example`):

```text
docker compose --env-file .env.example exec notification python -c "import jwt,time,uuid,os; print(jwt.encode({'sub': str(uuid.uuid4()), 'role': 'passenger', 'exp': int(time.time())+3600}, os.environ['JWT_SECRET'], algorithm='HS256'))"
```

Run the notification tests against real dependencies:

```text
NOTIFICATION_TEST_DATABASE_URL=postgresql://... RABBITMQ_TEST_URL=amqp://... python -m pytest notification/tests
```

Without those variables the PostgreSQL and broker tests are skipped and the rest runs against an
in-memory repository. The test database is truncated by the tests: never point them at real data.

## Failure behaviour and recovery

| Situation | What happens | What to do |
|---|---|---|
| Worker stopped | Events wait in the durable queue; the API keeps working | Start it; it catches up |
| Broker down | Worker retries with backoff and keeps delivering pending notifications | Nothing |
| Database down | API answers 503; worker leaves events unacknowledged and retries | Restore the database |
| Malformed message | Rejected without requeue (dead-lettered if the queue has a dead-letter exchange) | Inspect the producer |
| Delivery keeps failing | Notification becomes `failed` after 5 attempts, with the error type in `last_error` | Fix the channel; a `failed` row is not retried |

## Rollback

Redeploy the previous image tag. Migration `002_notification_service` only adds tables, so the
previous release runs against the migrated database. To remove the data as well:

```sql
DROP TABLE notifications, subscriptions, notification_preferences, event_subjects;
DELETE FROM schema_migrations WHERE version = '002_notification_service';
```

## Data retention

Notifications are history and are never deleted or overwritten. Subscriptions are deleted when the
passenger removes them. `processed_events` and `event_subjects` are operational and currently kept
indefinitely; a cleanup policy is needed before production.
