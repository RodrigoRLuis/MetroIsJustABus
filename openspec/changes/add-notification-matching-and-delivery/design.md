# Design

## Context

See proposal.md (Why). The current state that shapes the approach:

- `add-subscriptions-and-preferences` (#81) stores `subscriptions` (`account_id`, `target_type` line, stop or
  trip, `target_id`, `active`, indexed on `(target_type, target_id)`) and `notification_preferences`
  (`event_types`, a subset of `delay`, `cancellation`, `diversion`, `schedule_change`; no row means all four).
  Its TD-003 records how core event types map to those four event types of interest.
- `add-notification-history` (#84) stores `notifications` with `event_type`, `change_type` (the core event
  type), `event_version` (the core event's version, its TD-010), `occurred_at`, `delivered_at` (default
  `now()`), and `snapshot` (the event's data), with `UNIQUE (account_id, event_id)`. The application role cannot
  update a notification. The history API reads them, and `notification-v1.yaml` ties each snapshot to core's
  data schema by `change_type` and `event_version` 1.
- `add-core-event-consumer` (#86) runs `notification-worker`. Each event is handled in one transaction:
  `processed_events` for duplicates, then `latest_changes` for stale changes. A fresh change ends as
  `Outcome.ACCEPTED`, where the code says "Matching (#43) starts here". Database attempts are limited to 2 s and
  retried after 1, 2, 4 and 8 s, then the event is requeued and the worker exits.
- ADR-007: delivery is in-app only. Delivering is writing the notification into notification's store, and
  FR-NOT-04's retries apply to that write (2 s per attempt, 4 retries after 1, 2, 4 and 8 s).
- Core's events carry snapshots (TD-012 of `add-core-schema-and-contracts`). A trip event carries the trip with
  its `line_id` and `stops[]` (`stop_id`, `not_served`, `alternative_stop_id`) and an optional
  `cause_disruption_id`. A disruption event carries the disruption with its expanded `line_ids`, `stop_ids` and
  `trip_ids`. A line event carries the line with its stop sequence. A schedule event carries the schedule
  summary with its `line_id`. A stop event carries only the stop. Core's TD-012 states that
  `cause_disruption_id` lets notification treat one disruption and the trip events it causes as a single
  relevant change.
- The project context lists as open how notification gets the relations it needs for indirect matching:
  carried in core events, a local copy fed by events, or entered in notification. It must be settled with the
  team and recorded as an ADR. The core owner agreed to the first option on #43 on 2026-12-08, and ADR-011 is
  Accepted (approved there as ADR-010, renumbered after #126, task 6.4).
- Since #106, the worker accepts line and stop events at versions 1 and 2, and #120 does the same for schedule
  events. `line-v2` keeps `stops[].stop_id` and `schedule-summary-v2` keeps `line_id`, so matching reads the same
  fields at both versions.
- The core owner confirmed on 2026-12-08 that every event's `occurred_at` equals its snapshot's `updated_at`
  (TD-012 of `add-core-schema-and-contracts`), and that for each entity it gets newer with every committed
  change; two races on trips are fixed in #116 before it merges. So #86's stale check on `occurred_at` stands,
  which answers the question left open in #86's review.

## Goals / Non-Goals

**Goals:**

- Resolve the passengers affected by each fresh change, directly and indirectly, without calling core.
- Apply each passenger's preferences, and skip paused subscriptions.
- Deliver in-app at most once per passenger and change, atomically with the event's processing.
- Keep #86's guarantees: no change lost, none applied twice, bounded retries.

**Non-Goals:**

- Time windows (FR-SUB-04, #46). They will filter the same delivery step later.
- A local copy of lines, stops and trips (ADR-011 rejects it for now).
- Push to the browser. Web polls the history API (ADR-007).
- Notifications about changes notification consumed before this change was deployed. Those events are already
  processed and are not replayed.

## Decisions

### TD-001: Match on the relations carried in core's events (ADR-011)

Serves: FR-NOT-01, NFR-ARC-04, NFR-COM-04.

A pure function `targets_of(event)` returns the `(target_type, target_id)` pairs that the event's data names:

| Core event | Targets |
|---|---|
| `core.trip.*` without `cause_disruption_id` | the trip, its `line_id`, every `stops[].stop_id` and every non-null `stops[].alternative_stop_id` |
| `core.trip.*` with `cause_disruption_id` | none (TD-002) |
| `core.disruption.*` | every id in `line_ids`, `stop_ids` and `trip_ids` |
| `core.schedule.*` | its `line_id` |
| `core.line.updated`, `core.line.deactivated` | the line and every stop in its `stops` |
| `core.stop.updated`, `core.stop.deactivated` | the stop |

A passenger is affected when one of their active subscriptions has one of those targets. This is the first
option of the open decision, recorded as ADR-011 and approved by the core owner. Notification keeps no copy of
the network, adds no contract and no communication path, and never calls core.

Two limits are accepted. A stop event names no line, so it reaches only the stop's subscribers. A line edit
that changes travel times recomputes the line's trips that have not started, and core writes
`core.trip.scheduled` for them, which only ticketing receives (TD-008 of `add-schedules-and-trips`); the edit
reaches the subscribers of the line and its stops through `core.line.updated`, but not passengers subscribed
only to one of those trips. The core owner asked for this second limit to be recorded. If line subscribers must
hear about changes to their stops later, ADR-011 can be superseded by a local copy fed by line events.

- **A local copy of the network fed by core's events.** Rejected for now: notification would keep and order a
  second copy of lines, stops and trips, with gaps it cannot backfill, because it cannot call core. It would add
  only the stop-to-line direction.
- **Relations entered in notification.** Rejected: it duplicates core's data by hand, and it would drift.

### TD-002: Trip events caused by a disruption belong to the disruption's change

Serves: FR-NOT-03, FR-NOT-01.

A trip event with `cause_disruption_id` notifies nobody. The disruption's event notifies every subscriber of
the lines, stops and trips in its expanded scope, which includes the trips whose events it causes. So one
disruption that cancels forty trips is one notification per passenger, not forty-one. This follows core's
TD-012, and the order in which the events arrive does not matter. A trip event without a cause (for example,
staff delaying one trip) is matched as in TD-001.

The core owner confirmed this on 2026-12-08: a disruption's `trip_ids` hold every trip it has ever affected,
because core never removes a trip from it (TD-006 of `add-disruption-management`). When a window is shortened,
the trips that leave it get a trip event with the cause and stay in `trip_ids`, so the disruption's updated event
reaches their subscribers with the new window.

- **Notify trip subscribers on the trip event and others on the disruption.** Rejected: a trip subscriber is
  also in the disruption's scope, so they would get both.
- **Deduplicate on `cause_disruption_id` per passenger.** Rejected: it needs a second uniqueness rule besides
  `(account_id, event_id)` and depends on which of the two events arrives first.

### TD-003: The event type of interest comes from the core event type

Serves: FR-SUB-03, FR-NOT-01.

`interest_of(event)` implements the mapping of #81's TD-003, with two changes from the core owner's answers of
2026-12-08. A trip event maps by its type: `delayed` to `delay`, `cancelled` to `cancellation`, `diverted` to
`diversion`, `withdrawn` to `schedule_change`. `core.trip.updated` maps to none, because core writes it only for
a capacity change (TD-008 of `add-schedules-and-trips`). A `core.trip.reinstated` without a cause comes from a
schedule, and core sends it with `status` `cancelled` when the trip comes back inside an open cancellation. So it
maps by the snapshot's `status`, not by the event name: `cancelled` to `cancellation`, otherwise
`schedule_change`, like the `core.trip.withdrawn` it reverses. A reinstatement with a cause notifies nobody
(TD-002). A disruption event maps by its data's `type`. Schedule, line and stop events map to
`schedule_change`. `core.account.deleted` is not a notification, and `core.line.created` and
`core.stop.created` concern nothing anyone can be subscribed to yet, so they map to none and deliver nothing. A
passenger is notified when the event type is in their stored `event_types`, or when they have no stored
preferences.

- **Store the core event type in preferences.** Rejected in #81's TD-003 already.
- **Keep `core.trip.reinstated` as `cancellation`.** Rejected: a reinstatement without a cause brings back a trip
  that a schedule had withdrawn, and with `status` `cancelled` the trip is not running at all.
- **Keep `core.trip.updated` as `schedule_change`.** Rejected: a capacity change does not change when or where a
  trip runs, and passengers who want schedule changes would get noise.

### TD-004: Deliver in one statement, in the event's transaction

Serves: FR-NOT-02, FR-NOT-03, NFR-REL-01, NFR-COM-06.

When `EventService.handle` accepts a change, it asks the repository to deliver it. The repository runs one
statement in the transaction that `handle_event` already opens:

```sql
INSERT INTO notifications
    (account_id, event_id, event_type, change_type, event_version, occurred_at, snapshot)
SELECT DISTINCT s.account_id, %(event_id)s, %(event_type)s::text, %(change_type)s::text,
    %(event_version)s, %(occurred_at)s, %(snapshot)s
FROM subscriptions s
LEFT JOIN notification_preferences p ON p.account_id = s.account_id
WHERE s.active
  AND (s.target_type, s.target_id) IN (SELECT * FROM unnest(%(types)s::text[], %(ids)s::uuid[]))
  AND (p.account_id IS NULL OR %(event_type)s::text = ANY (p.event_types))
ON CONFLICT (account_id, event_id) DO NOTHING
```

It returns the number of rows it inserted. `DISTINCT` gives one row to a passenger with several matching
subscriptions. The unique key makes a redelivered event a no-op, although `processed_events` already stops it
before this point. The processed record, the stale check and the notifications commit together, or nothing
does, so a change is delivered once or retried whole. The snapshot is the event's `data` as received, which
satisfies the contract's `oneOf` by `change_type` and `event_version`: the contract has a branch for every
version the worker handles (#84, #106). `delivered_at` is the transaction's `now()` in UTC. The text
parameters are cast, because psycopg sends Python strings untyped. Changed while applying: the text said the
worker accepts only version 1, which #106 changed.

- **Read the subscribers, then insert row by row from Python.** Rejected: more round trips under the 2 s limit,
  and the same result.
- **Deliver in a second transaction after the event's.** Rejected: a crash between them would lose the
  notifications of a change already recorded as processed (FR-NOT-05).

### TD-005: Failures and retries are the worker's, and nothing is marked failed

Serves: FR-NOT-04, FR-NOT-05, NFR-COM-05.

Delivery is a write to notification's own database, so the failure it expects is a database outage, and then
the event's whole transaction fails with it. #86's worker already retries it after 1, 2, 4 and 8 s with 2 s per
attempt, which is ADR-007's delivery policy. After the last attempt, it requeues the event and exits so that the
container restarts. The change is delivered when the database is back, and never twice (TD-004). A notification
is stored only once delivered, so its status is `delivered_at`. There is no "failed" row to store, because the
store that would hold it is the one that failed. Instead, the event stays in the queue and the worker turns
unhealthy (#86's TD-007).

Any other error while the worker handles a valid event, delivery included, is specific to that event, such as a
defect. Since #122 the worker retries such an event through the retry queue after 1, 2, 4 and 8 s, and after the
fourth retry it rejects the event to `notification.core-events.v1.dlq` with an `ERROR` line (TD-006 of
`add-event-delivery-retries`). There it waits for inspection; nothing replays it. Changed while applying: this
decision said that delivery can fail only through the database, which #122 changed.

- **Store a failed status after the limit.** Rejected: it cannot be written while the database is down. Dropping
  the event to the dead-letter queue during an outage would lose the change for every passenger it concerns
  (FR-NOT-05, Must), so an outage keeps the event in the queue, and only an error specific to one event reaches
  the dead-letter queue.

### TD-006: Stale and duplicate changes notify nobody

Serves: FR-NOT-03, NFR-REL-06.

Only `Outcome.ACCEPTED` delivers. A duplicate was delivered when it was first processed. A stale change is
older than one the passengers were already told about, so telling them now would show outdated information as
news.

### TD-007: Count, never the accounts, in the logs

Serves: NFR-OBS-01, NFR-SEC-06.

The worker's existing outcome line becomes `<event type>: accepted, <n> notifications`, with the event's
`correlation_id`. Account ids, subscription ids and snapshots are never logged.

### TD-008: Layering

Serves: NFR-MNT-01.

- `notification/events/matching.py` (new): `targets_of(event)` and `interest_of(event)`. These are pure
  functions with no SQL and no broker, unit-tested over every event type.
- `notification/events/service.py`: after `ACCEPTED`, it calls `store.deliver(...)` when there is an event type
  and at least one target, and carries the count in `Result`.
- `notification/events/repository.py`: `deliver(...)` with the statement of TD-004.
- `notification/worker.py`: only the log line changes, through `Result.describe()`.

## Cross-component interactions

| Interaction | Sync / async and why | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| core → broker → notification | Asynchronous: core must not depend on notification (NFR-COM-04, ADR-001) | `contracts/events/*` (unchanged) | #86: 2 s per database attempt, retries after 1, 2, 4, 8 s, then requeue and exit | The change waits in the durable queue (FR-NOT-05) | `processed_events` and `UNIQUE (account_id, event_id)` | One local transaction per change; no multi-component operation |
| web → notification | Unchanged (#84) | `notification-v1.yaml` (unchanged) | Unchanged | Unchanged | Reads only | Reads only |

## Data

No new table, column or migration. `notifications` (owned by notification) gains rows written by the
application role, which already has `INSERT`. Lifecycle and retention are unchanged from #84 and ADR-007: a
notification is kept until the account is deleted, and it is never updated. The matching query uses the
`subscriptions_target_idx` index of #81, `notification_preferences`' primary key, and the unique key of
`notifications`.

## Risks / Trade-offs

- [A disruption's `trip_ids` miss a trip whose events carry its id] → Ruled out by the core owner on 2026-12-08:
  `trip_ids` only grow (TD-002). An integration test pins the expected shape with the contract's example.
- [Core starts writing `core.trip.updated` for a change passengers should hear about] → The core owner said no
  other case is planned. A new case would need `interest_of` and `docs/notification.md` to change together.
- [A disruption on a busy line matches many subscriptions] → One statement inserts them all. The worker's 2 s
  statement limit applies. At the project's scale (hundreds of passengers) this stays far below it.
- [Changes consumed before deployment are not notified] → Accepted (Non-Goals). Nothing is deployed with real
  subscriptions yet.

## Migration Plan

1. ADR-011 is approved by the core owner before implementation. Done on #43 on 2026-12-08.
2. #81, #84 and #86 merge first. This branch starts from #86's branch and is updated from `main` after them.
3. Deploy as usual. There is no migration, and the new image starts delivering on the next change it consumes.
4. Rollback: redeploy the previous image. Changes are consumed again without delivery, and notifications
   already delivered stay readable.
