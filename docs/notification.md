# Notification service

Notification owns passengers' subscriptions, notification preferences, the matching of core changes to
subscribers, delivery and notification history (FR-SUB, FR-NOT). Delivery is in-app only (ADR-007).
Notification never calls core (ADR-001). It learns about changes only from core events, and it verifies access
tokens itself with core's public key (ADR-005).

Status: subscriptions and preferences (FEAT-NOT-02, change `add-subscriptions-and-preferences`), the
notification history API with its store (FEAT-NOT-06, change `add-notification-history`) and the consumption
of core events (FEAT-NOT-03, change `add-core-event-consumer`), and matching and delivery (FEAT-NOT-04 and
FEAT-NOT-05, change `add-notification-matching-and-delivery`) and time windows (FEAT-NOT-07, change
`add-notification-time-windows`) are implemented. The `outbox-relay` task of `core-worker`, core's background
worker, publishes the changes core commits ([ADR-013](adr/013-core-background-worker.md), change
`add-event-publishing`), so a change made through core's API reaches the passengers it concerns.

## Passenger API

The contract is [`contracts/openapi/notification-v1.yaml`](../contracts/openapi/notification-v1.yaml). Every
operation below needs an access token with role `passenger` (`Authorization: Bearer <token>`). The account is
always the token's `sub`; a request never names an account.

| Operation | Success | Error codes |
|---|---|---|
| `GET /api/v1/subscriptions` | `200` with all of the passenger's subscriptions, newest first | `AUTHENTICATION_REQUIRED` 401, `FORBIDDEN` 403, `DEPENDENCY_UNAVAILABLE` 503 |
| `POST /api/v1/subscriptions` `{target_type, target_id}` | `201` with the new, active subscription | `VALIDATION_ERROR` 400, 401, 403, `SUBSCRIPTION_ALREADY_EXISTS` 409, `SUBSCRIPTION_LIMIT_REACHED` 422, 503 |
| `PATCH /api/v1/subscriptions/{subscription_id}` `{active}` | `200` with the paused or resumed subscription | 400, 401, 403, `SUBSCRIPTION_NOT_FOUND` 404, 503 |
| `DELETE /api/v1/subscriptions/{subscription_id}` | `204` | 400, 401, 403, `SUBSCRIPTION_NOT_FOUND` 404, 503 |
| `GET /api/v1/notification-preferences` | `200` with `{event_types}` | 401, 403, 503 |
| `PUT /api/v1/notification-preferences` `{event_types}` | `200` with the stored `{event_types}` | 400, 401, 403, 503 |
| `GET /api/v1/notification-preferences/time-windows` | `200` with `{time_windows}` | 401, 403, 503 |
| `PUT /api/v1/notification-preferences/time-windows` `{time_windows}` | `200` with the stored `{time_windows}`, in the order sent | 400, 401, 403, 503 |
| `GET /api/v1/notifications?limit=&cursor=` | `200` with one page `{items, next_cursor}` of the passenger's notifications, newest first | `VALIDATION_ERROR` 400, 401, 403, 503 |
| `GET /api/v1/notifications/{notification_id}` | `200` with the notification | 400, 401, 403, `NOTIFICATION_NOT_FOUND` 404, 503 |
| `POST /api/v1/notifications/{notification_id}/read` | `200` with the notification, read | 400, 401, 403, `NOTIFICATION_NOT_FOUND` 404, 503 |
| `POST /api/v1/notifications/read` `{up_to}` | `200` with `{unread}`, the count left | `VALIDATION_ERROR` 400, 401, 403, 503 |
| `GET /api/v1/notifications/unread-count` | `200` with `{unread}` | 401, 403, 503 |

Rules that clients rely on:

- `target_type` is `line`, `stop` or `trip`; `target_id` is the core id in lower-case UUID form. Notification
  does not check that the id exists in core. An unknown id simply never matches a change.
- One subscription per passenger and target, enforced by a database constraint. Retrying a subscribe is safe:
  it answers `409 SUBSCRIPTION_ALREADY_EXISTS`, which web can show as "already subscribed".
- At most 100 subscriptions per passenger. For that reason the list is not paginated.
- A subscription id of another account answers `404 SUBSCRIPTION_NOT_FOUND`, exactly like an unknown id. The
  same holds for notifications (`404 NOTIFICATION_NOT_FOUND`).
- The notification list is ordered by `delivered_at`, then `notification_id`, newest first. `limit` is 1 to
  100 (default 20). Pass `next_cursor` as `cursor` to read the next page; it is `null` on the last page. The
  cursor is opaque: do not build or parse it. A notification delivered while the passenger pages shows up on
  a new first page, never on a later one, so the pages never repeat or skip a notification.
- A notification held for the passenger's time windows is neither listed nor readable by id (`404
  NOTIFICATION_NOT_FOUND`) until its `delivered_at` (see Time windows). It cannot be marked read either, and
  it is not in the unread count until then.
- Marking read is safe to retry: a notification keeps its first `read_at` (see Read state).
- Every error body is `{"error": {"code", "message", "correlation_id"}}`. Branch on `code`, never on
  `message`.

## Event types of interest

Preferences are the set of event types a passenger wants to hear about. There are no channel preferences,
because delivery is in-app only. A passenger who never set preferences gets all four. An empty list means no
notifications.

| Event type | Core events it covers |
|---|---|
| `delay` | `core.trip.delayed`; `core.disruption.*` with type `delay` |
| `cancellation` | `core.trip.cancelled`; `core.trip.reinstated` with status `cancelled`; `core.disruption.*` with type `cancellation` |
| `diversion` | `core.trip.diverted`; `core.disruption.*` with type `diversion` |
| `schedule_change` | `core.trip.withdrawn`; `core.trip.reinstated` with any other status; `core.schedule.published`, `core.schedule.withdrawn`, `core.line.updated`, `core.line.deactivated`, `core.stop.updated`, `core.stop.deactivated` |

A reinstated trip maps by its snapshot's `status`, not by the event's name. Core reinstates a trip when a schedule
brings it back, and inside an open cancellation it sends the event with status `cancelled`: the trip still does
not run. `core.trip.updated` is written only for a capacity change, which changes neither when nor where a trip
runs, so it notifies nobody. A trip event that carries `cause_disruption_id` notifies nobody either (see Who is
notified). `core.line.created` and `core.stop.created` concern nothing anyone can be subscribed to yet.
`core.trip.scheduled` does not reach notification (`contracts/README.md`): `core.schedule.published` already
covers a schedule publish. `core.account.deleted` is cleanup, not a notification (ADR-007).

## Time windows

A passenger can keep a list of time windows: the times when they want to receive notifications (FR-SUB-04).
Windows and event types are separate resources, replaced separately. A passenger who never set windows, or who
stored an empty list, receives notifications at any time.

```json
{"time_windows": [
  {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "07:00", "end": "09:30"},
  {"days": ["sat"], "start": "22:00", "end": "02:00"}
]}
```

- `days` lists one to seven distinct days from `mon` to `sun`. `start` and `end` are `HH:MM` from `00:00` to
  `23:59`.
- Times are read on the `Europe/Lisbon` wall clock, the clock passengers live by, in summer and in winter.
- A window runs from `start`, included, to `end`, not included.
- A window whose `end` is before its `start` passes midnight and belongs to the day it starts: the `sat` window
  above includes Sunday at 01:00, not Saturday at 01:00.
- A window whose `start` equals its `end` lasts the whole day.
- At most 10 windows. They may overlap; a moment inside any of them is inside.
- `PUT` replaces the whole list under the passenger's lock, so a retried or concurrent `PUT` leaves one whole list.
  A malformed list answers `400 VALIDATION_ERROR` with the field and rule in `message`, and the stored list does
  not change.

Held delivery: when a change reaches a passenger who has windows, the moment of delivery decides, not the
change's `occurred_at`.

- Inside a window, the notification is delivered at once.
- Outside every window, the notification is stored in the same transaction but held: its `delivered_at` is the
  next moment a window opens. For example, a change at 06:30 on a Tuesday, for the windows above, is delivered at
  07:00, and one at 10:00 on a Friday is delivered on Monday at 07:00.
- Daylight-saving changes follow the wall clock. On the night clocks go forward, a window that starts in the
  skipped hour opens at the jump, if it is still open then. On the night clocks go back, a window that covers
  the repeated hour includes it both times. A window wholly inside the skipped hour opens a week later.
- Nothing runs when the time comes: the history shows a notification once `delivered_at <= now()` on the
  database's clock. Until then it is not listed and its id answers `404 NOTIFICATION_NOT_FOUND`, as if it did not
  exist yet. It then shows at the top of a new first page, like any new delivery.
- Changing the windows applies to later deliveries only. A notification already held keeps its `delivered_at`.
- A held `delivered_at` is never earlier than the database's `now()`, even if the worker's clock is behind it, so
  it cannot appear below pages already read.

## Who is notified

Notification finds the passengers a change concerns only from the lines, stops and trips that core's event
names ([ADR-011](adr/011-matching-from-event-relations.md)). It keeps no copy of the network and never calls
core. A change reaches every passenger with an active subscription to one of its targets:

| Core event | Targets |
|---|---|
| `core.trip.*` | the trip, its `line_id`, every stop in `stops` and every non-null `alternative_stop_id` |
| `core.disruption.*` | every line, stop and trip in its expanded scope: `line_ids`, `stop_ids` and `trip_ids` |
| `core.schedule.published`, `.withdrawn` | its `line_id` |
| `core.line.updated`, `.deactivated` | the line and every stop in its `stops` |
| `core.stop.updated`, `.deactivated` | the stop |

- A trip event with `cause_disruption_id` notifies nobody. The disruption's own event reaches everyone in its
  scope, which always includes that trip, so a disruption that cancels forty trips is one notification per
  passenger. The order in which the events arrive does not matter.
- Of those passengers, one is notified when the change's event type is in their preferences, or when they never
  set preferences. Paused subscriptions never match.
- A passenger gets at most one notification per change, even when several of their subscriptions match it.
- Duplicate and stale changes (see Event worker) notify nobody.
- Two limits are accepted (ADR-011). A stop event names no line, so it reaches only the stop's subscribers. A
  line edit that changes travel times recomputes the line's unstarted trips with `core.trip.scheduled`, which
  notification does not receive: the `core.line.updated` reaches the subscribers of the line and its stops, but
  not passengers who follow only one of those trips.
- A subscription to an id that core never names in an event never matches.

Delivery is in the transaction that records the event as processed (see Event worker), so a change is delivered
once or retried whole. One statement reads the matched passengers with their time windows, and one stores every
notification. `occurred_at` is the event's. `delivered_at` is the time of that transaction, in UTC, or, for a
passenger outside their windows, the next opening (see Time windows). Changes consumed before delivery was
deployed are not replayed.

## Notifications

Under ADR-007 delivery is in-app: a notification is delivered when notification stores it for the account, and
web shows it by polling `GET /api/v1/notifications`. That list is also the passenger's notification history
(FR-NOT-06). A notification's content never changes after delivery: a later change to the same trip, for
example, is a new notification. Only `read_at` is set, once, when the passenger reads it (see Read state).

| Field | Meaning |
|---|---|
| `notification_id` | Notification's own id |
| `event_type` | The event type of interest (`delay`, `cancellation`, `diversion`, `schedule_change`), as in the preferences |
| `change_type` | The core event that caused it (below) |
| `event_version` | The version of that core event. With `change_type` it selects the snapshot's schema |
| `occurred_at` | When the change happened in core: the event's `occurred_at` |
| `delivered_at` | When notification delivered it: when it stored the notification, or the opening of the passenger's next time window for a held one. This is the delivery status: a passenger can only read delivered notifications |
| `read_at` | When the passenger marked it read, or `null` while it is unread. Never earlier than `delivered_at` |
| `snapshot` | The event's `data`, unchanged: the trip, disruption, schedule, line or stop as core published it with the change |

A notification carries no text. Web builds the sentence from `event_type` and `change_type` with its translation
files, and renders the snapshot with the components it uses for core's resources. A disruption snapshot
includes the staff's passenger-facing `description`.

`change_type` is one of 16 core event types. The snapshot follows the data schema in `contracts/` of that event
at its `event_version`:

| `change_type` | `event_version` | `snapshot` schema |
|---|---|---|
| `core.trip.delayed`, `.cancelled`, `.reinstated`, `.diverted`, `.updated`, `.withdrawn` | 1 | `schemas/trip-event-data-v1.schema.json` |
| `core.disruption.registered`, `.updated`, `.resolved`, `.withdrawn` | 1 | `schemas/disruption-v1.schema.json` |
| `core.schedule.published`, `.withdrawn` | 1 | `schemas/schedule-summary-v1.schema.json` |
| `core.schedule.published`, `.withdrawn` | 2 | `schemas/schedule-summary-v2.schema.json`: the schedule has no `outdated` |
| `core.line.updated`, `.deactivated` | 1 | `schemas/line-v1.schema.json` |
| `core.line.updated`, `.deactivated` | 2 | `schemas/line-v2.schema.json`: each stop of the line also has `travel_minutes` |
| `core.stop.updated`, `.deactivated` | 1 | `schemas/stop-v1.schema.json` |
| `core.stop.updated`, `.deactivated` | 2 | `schemas/stop-v2.schema.json`: `latitude` and `longitude` are numbers, never `null` |

Creations (`core.line.created`, `core.stop.created`) and `core.account.deleted` never notify anyone. Because
the notification contract refers to these core schemas, a breaking change to one of them needs a coordinated
change to `notification-v1.yaml` as well. Since #93, core writes its line and stop events with `event_version`
2, and since #98 its schedule events. So line, stop and schedule notifications have version 1 or 2, and every
other notification has version 1. History is never rewritten: notifications from before the move keep version
1 and their v1 snapshot, next to the new v2 ones (TD-003 of `accept-network-events-v2`, TD-002 of
`accept-schedule-events-v2`).

## Read state

Web shows a badge with the number of unread notifications (#162), so notification keeps whether each passenger
has read each notification (#164, `add-notification-read-state`). The read state is on the server, so it follows
the passenger across devices and sessions.

- A notification is unread (`read_at: null`) when it is delivered, and so is a held one when its window opens.
- `POST /api/v1/notifications/{notification_id}/read` marks one notification read. Marking it again answers the
  same notification with its first `read_at`. Another passenger's notification, or a held one, answers `404
  NOTIFICATION_NOT_FOUND` and is not changed.
- `POST /api/v1/notifications/read` with `{"up_to": "<UTC instant>"}` marks read every unread notification
  delivered at or before `up_to`, and none after it. Send the `delivered_at` of the newest notification shown,
  exactly as received: it keeps its microseconds, so that notification is included.
  - `up_to` must end in `Z`, with up to six fractional digits. A local time such as `2026-10-25T01:30:00` or an
    offset such as `+01:00` is rejected with `400 VALIDATION_ERROR`, because 01:30 happens twice in Lisbon on
    the night the clocks go back.
  - An `up_to` in the future counts as now, so a notification held for a later window stays unread.
  - The answer is `{"unread": n}`, the count left, so web can update the badge without another call.
- `GET /api/v1/notifications/unread-count` answers `{"unread": n}`: the passenger's delivered notifications
  that are unread. It reads a partial index of unread rows only, so it stays cheap to poll however long the
  history is. How often web polls it is #162's choice.
- Both marks are single conditional updates (`... AND read_at IS NULL`), so retries and two requests at the
  same time set each `read_at` once. Every time comparison uses the database's clock, the one that decides when
  a held notification becomes visible.
- Notifications delivered before migration `007_read_state` start read, so nobody gets a badge for their whole
  history. Their `read_at` is the migration's time, not a read by the passenger. Notifications held at that
  moment start unread.

To roll back the read state: redeploy the previous image, which works with the `read_at` column in place. Only
if the column itself must go, run `007_read_state.rollback.sql` afterwards. It drops the read state, and applying
the migration again marks every delivered notification read.

## Event worker

`notification-worker` runs `python -m notification.worker` from the notification image. It consumes the durable
queue `notification.core-events.v1`, which the broker's declarative definitions (`infra/rabbitmq/definitions.json`,
#114) bind to the 19 event types whose contract in `contracts/events/` lists notification in `x-consumers`. The
worker takes its queue name and those event types from the same contracts. It declares the queue (durable, no
arguments, as in the definitions) so that it can start before the definitions are loaded, and leaves the bindings,
the dead-letter policy and the retry policy to the definitions. The passenger API does not use the broker.

Run exactly one `notification-worker` (one replica, `prefetch_count=1`). Events are then stored one transaction
after another, so a later notification never has an earlier `delivered_at` than one already visible. "Read up to"
relies on that: with several workers, a notification committed late with an earlier `delivered_at` could be marked
read without being shown. Before scaling the worker out, revisit that risk in the design of
`add-notification-read-state` (archived, Risks).

For each message, one at a time:

1. **Validate.** The body must be a JSON object that follows its event contract: the envelope, an `event_version`
   that notification handles for that event type, and the data schema of that version. Notification handles
   versions 1 and 2 of the six network events (`core.stop.*` and `core.line.*`: `created`, `updated`,
   `deactivated`) and of the two schedule events (`core.schedule.published`, `.withdrawn`), and version 1 of every
   other event type (`HANDLED_EVENT_VERSIONS` in `notification/events/contract.py`). Fields that the contract does
   not define are ignored. Any other version is rejected with the reason `event_version: const 1` or
   `event_version: enum [1, 2]`, also when core adds a later contract (`-v3.schema.json`), until notification
   handles it. A message that fails is rejected without requeue, and one `ERROR` line gives the reason (field and
   rule, never the value) and the `event_id` if it has one. The broker's dead-letter policy
   (`notification-dead-letter`, in the definitions) moves the message to `notification.core-events.v1.dlq`, where
   it waits for inspection; nothing replays it. See [broker-topology.md](broker-topology.md) before purging that
   queue. The next message is then processed.
2. **Apply, in one transaction.** The `event_id` goes into `processed_events`. If it is already there, the event
   is a `duplicate` and nothing else happens. Otherwise:

   | Event | Effect |
   |---|---|
   | `core.account.deleted` | Deletes the account's subscriptions, preferences, time windows and notifications (ADR-007) |
   | Every other event type | Moves `latest_changes` forward for its line, stop, trip, schedule or disruption. An event older than the newest change of the same resource is `stale` and has no effect. Fresh events are `accepted` and delivered to the passengers they concern in the same transaction (see Who is notified) |

3. **Acknowledge** only after the commit. If the worker stops between the commit and the acknowledgement, the
   broker delivers the event again and step 2 finds it as a `duplicate`.

Staleness compares `occurred_at` as instants, so offsets and daylight-saving changes cannot reorder changes. Two
changes with the same `occurred_at` are both applied.

Failures follow the notification delivery budget: 2 s per attempt, then retries after 1, 2, 4 and 8 s. The worker
first decides what kind of failure it has (TD-006 of `add-event-delivery-retries`), because only a failure of
this one event may use up this event's retries:

| Failure | Behaviour |
|---|---|
| Malformed or unsupported event | Rejected without requeue at once, to `notification.core-events.v1.dlq` (step 1). Retrying cannot fix it |
| Database unreachable or too slow | The event is retried in the worker after 1, 2, 4 and 8 s. After the last attempt it goes back to the queue unacknowledged, and the worker exits with status 1. It does not use the retry queue: an outage fails every event, and would otherwise push the whole queue into the dead-letter queue within seconds |
| Any other error with a valid event | The event is specific to this message, so the worker retries it later and moves on. It publishes a copy to the `notification.retry` exchange, with the AMQP header `retry_count` (1 to 4) and a per-message expiration of 1, 2, 4 or 8 s, and acknowledges the original only once the broker has confirmed the copy. The copy waits in `notification.core-events.v1.retry`; when it expires, the queue's `notification-retry` policy returns it to `notification.core-events.v1`, and never to ticketing. When the fourth retry also fails, the worker rejects the event without requeue, so it reaches `notification.core-events.v1.dlq`, and logs one `ERROR` line with the event type, `event_id`, `correlation_id`, the number of attempts and the error type. Each retry logs a `WARNING` line. The events behind the failing one are processed meanwhile |
| The broker does not confirm the retry copy | No copy exists, so the original goes back to the queue unacknowledged, and the worker handles it as a lost connection (next row) |
| Broker unreachable at start or after a lost connection | The connection is retried. After the last attempt the worker exits with status 1. Five lost connections in a row without progress also end it |
| SIGTERM (`docker compose stop`) | The current event is finished, then the worker closes the connection |

Delivery is part of the event's transaction, so a failure during delivery records nothing of the event. When
notification's own database fails, the event is retried in the worker, never through the retry queue, then stays
in the queue as the table says, and it is delivered once when the database is back. Nothing is stored as failed,
because the store that would hold it is the one that failed. Any other error during delivery is handled as any
other error with a valid event: it follows the retry queue, and after the fourth retry the event waits in
`notification.core-events.v1.dlq`.

If the worker stops after the broker confirmed a retry copy and before it acknowledged the original, the event is
delivered from both queues; the `processed_events` record applies it once (step 2). The same event may then also
reach the dead-letter queue twice, with the same `event_id`. Inspect and purge the dead-letter queue as
[broker-topology.md](broker-topology.md) describes.

After an exit, compose's `restart: unless-stopped` starts the worker again, and the events wait in the queue
throughout. The healthcheck (`python -m notification.worker --healthcheck`) passes while the worker's heartbeat
file has changed in the last 15 s, which it does on every wait for a message and after every event, but not
when it connects. A worker that is stuck in retries, or that restarts into the same failure, therefore shows as
unhealthy after two failed checks. Each restart resets the status to starting, so while the database is down
`docker compose ps` alternates between starting and unhealthy, and the restart count grows. At start, the worker logs its version, commit and queue.
Every outcome is one JSON line with the event's `correlation_id`, for example
`core.trip.delayed 9a3e...: accepted, 2 notifications`, `core.trip.delayed 3b7d...: accepted, 3 notifications,
1 held` (the `held` part appears only when a notification waits for a time window), `core.trip.cancelled 1f0c...:
stale` or `core.account.deleted 6edd...: account data deleted: 2 subscriptions, 1 notification_preferences, 2
notification_time_windows, 5 notifications`.

## Data, lifecycle and retention

Notification's own PostgreSQL database (`notification_db`). Migrations live in `notification/migrations/` and
are applied by the one-off `notification-migrate` step (ADR-004).

| Table | Contents | Lifecycle and retention (NFR-DAT-01) |
|---|---|---|
| `processed_events` | Id of every consumed core event, for deduplication | Written by `notification-worker` in the transaction of the event's effect. Kept without a time limit, because a duplicate can arrive long after the original. A purge of old rows is the follow-up if it grows. No personal data. |
| `subscriptions` | One row per passenger and target, with `active` | From subscribe until the passenger removes it (the row is deleted, not kept as history) or the account is deleted. Pausing keeps the row. A subscription to a trip that has run stays until removed. |
| `notification_preferences` | One row per account that has set preferences | Until the account is deleted; replacing overwrites the row. No row means all four event types. |
| `notification_time_windows` | One row per window: account, position in the list, days, start and end | Until the passenger replaces the list (the old rows are deleted) or the account is deleted. No rows means no restriction. |
| `notifications` | One row per delivered or held notification: account, core event, event and change type, instants, snapshot, and `read_at`. At most one per account and core event (unique constraint) | Written by `notification-worker` when it delivers a change, until the account is deleted. A held row has a future `delivered_at` and is hidden until then. The content is never updated: the application role may update only `read_at` (a column grant of migration 007), so history cannot be rewritten. `read_at` is set once by the passenger, never cleared by the API, and goes with its row. It records when a passenger read something, so it is not logged or shown to staff. No time-based limit. |
| `latest_changes` | One row per line, stop, trip, schedule and disruption: the newest `occurred_at` consumed and its event | Updated in place by `notification-worker`. It is a consumer watermark, not history. Kept without a time limit. No personal data. |

When an account is deleted, its subscriptions, preferences, time windows and notifications, held ones included,
are deleted too (ADR-007), read state included.
`notification-worker` does this in one transaction when it consumes `core.account.deleted`. Afterwards only the
event id remains, in `processed_events`, and the log line gives counts, never the account id. Snapshots hold
core's public network data; the only personal data in these tables is the account id. An access token stays
valid for up to 30 minutes (ADR-005), so a subscription written with it after the deletion was processed would
remain; this is a known follow-up with the core owner.

## Configuration

| Variable | Purpose |
|---|---|
| `NOTIFICATION_DATABASE_URL` | Application role (`notification_app`), data rights only. Used by the API and by `notification-worker` |
| `NOTIFICATION_MIGRATION_DATABASE_URL` | Migration role, used only by `notification-migrate` |
| `JWT_PUBLIC_KEY` | Core's RS256 public key in PEM form. Must match core's `JWT_PRIVATE_KEY` in every environment. Notification checks it at startup with core's `platform_common.auth`: a missing or placeholder key, or an RSA key under 2048 bits, stops it with an error that names the variable. Run `make dev-keys` for a local pair. |
| `RABBITMQ_URL` | Broker, for `notification-worker` only. Compose builds it for the `notification` broker user from `RABBITMQ_NOTIFICATION_PASSWORD` (ADR-016) |

Database calls use a 2 s connect timeout. The API's statement timeout is 150 ms; when the database is
unreachable or slow, the passenger endpoints answer `503 DEPENDENCY_UNAVAILABLE`, and every other component
keeps working. The worker's statement timeout is 2 s (see Event worker).

## Tests

- Unit: `python -m pytest -m "not integration" notification/tests tests/test_auth.py
  tests/test_platform_db.py tests/test_notification_deployment.py`. The worker's unit tests use a fake broker
  that follows RabbitMQ's redelivery rules.
- Integration, against a real PostgreSQL and RabbitMQ: `make test-integration` (runs
  `notification/tests/integration/`, `tests/integration/test_core_to_notification_events.py` and
  `tests/integration/test_core_to_notification_delivery.py` among others).
- Contract: `python -m pytest tests/test_contracts.py` validates `notification-v1.yaml` and its examples.
  The integration tests validate every response against it.
