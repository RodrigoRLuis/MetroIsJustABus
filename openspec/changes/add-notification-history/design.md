# Design

## Context

See proposal.md (Why). The current state that shapes the approach:

- `add-subscriptions-and-preferences` (#41, PR #81) gives notification its passenger API pattern: RS256 token
  verification with core's `platform_common/auth.py` (`require_auth`, adopted after #83 merged),
  `platform_common.db.connect` with a 2 s connect
  and a 150 ms statement timeout, `503 DEPENDENCY_UNAVAILABLE`, `notification-v1.yaml` in OpenAPI 3.1.0, and
  `testsupport/tokens.py` for test tokens. Its migration is `003_subscriptions`. That change is not on `main`
  yet, so this branch starts from its branch.
- ADR-007 (merged in #80) decides that delivery is in-app only:
  a notification is delivered when notification stores it for the account, web reads it through notification's
  REST API by polling, the web list is also the history (FR-NOT-06), and an account's notifications are
  deleted with the account. Its design leaves a time-based retention limit for history to #45.
- `add-subscriptions-and-preferences` TD-001 deferred the `notifications` table because its delivery status
  and deduplication key were still open. ADR-007 has since settled delivery, which TD-001 below relies on.
- Core events carry full snapshots: every `core.trip.*` event the trip (`trip-event-data-v1`), every
  `core.disruption.*` event the disruption with its scope and passenger-facing `description`, and the line,
  stop and schedule events their line, stop and schedule summary. Instants are UTC with a `Z` suffix, and
  schedule times are service day plus local time up to `47:59`.
- Core's trip list (`GET /api/v1/trips`) already pages with an opaque base64url cursor and returns
  `{items, next_cursor}`. Web will consume both lists.
- Nothing writes notifications yet: matching (#43) waits for the decision on how notification gets line, stop
  and trip relations, and delivery (#44) builds on it.

## Goals / Non-Goals

**Goals:**

- The store and the read API for delivered notifications, so #60 can build the notification screen and #44
  knows what to write.
- History that cannot be rewritten and a delivery that cannot be stored twice, both guaranteed by the database.

**Non-Goals:**

- Writing notifications: matching (#43), delivery and its retries (#44). Tests insert rows directly.
- Deleting notifications on `core.account.deleted` (ADR-007). It needs the event consumer (#42).
- Read or unread state, deleting single notifications, or filtering the list. No requirement asks for them.
- Push to the browser (WebSocket or SSE). ADR-007 makes polling the baseline.

## Decisions

### TD-001: The `notifications` table comes with the read API

Serves: FR-NOT-06, FR-HIS-01, NFR-DEP-08.

Migration `004_notifications` creates the table that #44 will write and this change reads. Under ADR-007 a
stored notification is a delivered one, so the table holds what the passenger reads plus the key that stops
duplicates (TD-005). It has no status or attempt columns: a write that fails leaves no row, and its retries
happen before the row exists (#44). Anything else #44 needs comes in its own additive migration.

- **Wait for #44 and create the table there.** Rejected: #44 waits for #43, which waits for a decision with
  the core owner, and #60 needs the contract now.
- **A delivery table with status and attempt columns now.** Rejected: it would guess #44's retry design, and
  nothing could ever set those columns while delivery is a database write in the same database.

### TD-002: The delivery status is `delivered_at`

Serves: FR-NOT-06, NFR-DAT-01.

Issue #45 asks for a notification "with its delivery status". Under ADR-007 every notification that a passenger
can read was delivered when it was stored, so the status the passenger can see is when: `delivered_at`, set by
the database when the row is inserted.

- **A `status` field (`pending`, `delivered`, `failed`).** Rejected: a passenger only ever reads stored rows, so
  only `delivered` could appear. A failed store leaves no row to mark, so #44 has to record its failed attempts
  somewhere other than this table.
- **Read or unread state.** Rejected: no requirement asks for it. History rows cannot be updated (TD-004), so a
  later read marker would be its own table.

### TD-003: Structured content with the core snapshot, and no text

Serves: FR-NOT-06, FR-HIS-01, NFR-COM-03.

A notification is `notification_id`, `event_type` (one of the four event types of interest from
`add-subscriptions-and-preferences` TD-003), `change_type` (the core event type), `event_version` (the core
event's version, TD-010), `occurred_at` (the event's),
`delivered_at` and `snapshot`: the event's `data`, unchanged. History therefore shows the line, stop, trip,
schedule or disruption as it was when the change happened, not as it is now. Web builds the sentence from
`event_type` and `change_type` with its translation files, the project rule for user-facing text, and renders the
snapshot with the components it already has for core's resources.

`change_type` is one of the 16 core event types that `add-subscriptions-and-preferences` TD-003 maps to an event
type of interest: `core.trip.delayed`, `.cancelled`, `.reinstated`, `.diverted`, `.updated`, `.withdrawn`;
`core.disruption.registered`, `.updated`, `.resolved`, `.withdrawn`; `core.schedule.published`, `.withdrawn`;
`core.line.updated`, `.deactivated`; `core.stop.updated`, `.deactivated`. Creations and `core.account.deleted`
never notify anyone.

The database checks `event_type` and `change_type` each on its own. A `CHECK` on the fixed pairs, such as
`delay` only with `core.trip.delayed` or `core.disruption.*`, is left to #43, which owns the mapping
(`add-subscriptions-and-preferences` TD-003). The core owner asked about it in the review of #84, and the
notification owner chose to keep it with #43.

- **A message text built by notification.** Rejected: user-facing text would be hard-coded in a backend and in
  one language.
- **Only ids, with web fetching the current state from core.** Rejected: the history would show today's state
  instead of the state then, web would make one core call per notification, and history would be unreadable
  while core is down (NFR-AVL-01).
- **Notification's own summary fields (line code, stop name, delay minutes).** Rejected for now: each event type
  would need a mapping that #44 owns, repeating fields core's schemas already define. Optional summary fields
  can be added later without a new version.

### TD-004: History is append-only, enforced by the database role

Serves: FR-HIS-01, NFR-DAT-01.

Migration `004_notifications` revokes `UPDATE` on `notifications` from `notification_app`, which keeps
`SELECT`, `INSERT` (#44) and `DELETE` (account deletion, ADR-007, #42). A later change to the same trip creates
a new notification. The earlier one cannot be overwritten, by mistake or otherwise (invariant 9).

- **Rely on the code never updating.** Rejected: one `REVOKE` makes the rule hold for every future code path,
  and a test can check it.
- **A trigger that rejects updates.** Rejected: same effect with more code, and it would also block the
  migration role if a data repair is ever authorised.

### TD-005: One notification per account and core event

Serves: FR-NOT-03, NFR-REL-01, NFR-COM-06.

`UNIQUE (account_id, event_id)`, where `event_id` is the core event's id. A redelivered or reprocessed event
repeats its `event_id`, so #44 can insert with `ON CONFLICT DO NOTHING` and never store a notification twice
(invariants 4 and 5). If #43 decides that several events are one relevant change, for example trip events
caused by one disruption, it adds that rule in its own change. This constraint stays true either way.

- **Deduplicate in the application.** Rejected: two concurrent workers would both pass a check (invariant 4).
- **Key on the target or the change type as well.** Rejected: `event_id` already identifies one event.

### TD-006: Notifications are kept for the life of the account

Serves: NFR-DAT-01, FR-HIS-01.

A notification lives from delivery until the account is deleted, when the consumer of `core.account.deleted`
deletes it (ADR-007, #42). There is no time-based limit.

- **A time limit (90 days, one year).** Rejected for the final delivery: FR-HIS-01 asks to retain notifications,
  volume is small in this project, and a limit needs a scheduled cleanup that the platform does not have yet.
  It can be added with measured volume, as a change to this retention rule.

### TD-007: Newest first, in pages linked by an opaque cursor

Serves: FR-NOT-06, NFR-SEC-08, NFR-PRF-01.

The list is ordered by `delivered_at DESC, id DESC` and read with a keyset condition on that pair, backed by
the index `(account_id, delivered_at DESC, id DESC)`. The repository reads `limit + 1` rows to know whether a
next page exists. `next_cursor` is base64url JSON `{"v": 1, "d": <delivered_at>, "n": <id>}` without padding,
the same scheme as core's trip cursor, decoded strictly: anything else answers `400 VALIDATION_ERROR`. `limit`
is 1 to 100, default 20. The response is `{items, next_cursor}`, as in core's `TripPage`. A cursor holds only a
position, so one taken from another account positions the caller in their own list and reveals nothing.

- **Offset or page numbers.** Rejected: each new notification shifts every page by one, so a passenger paging
  back sees a notification twice. Page totals would also cost a count per request.
- **No pagination, as for subscriptions.** Rejected: subscriptions are capped at 100, history grows without
  bound.
- **Order by `occurred_at`.** Rejected: a change notified late would appear below newer ones already seen, and a
  cursor over it would skip it.

### TD-008: Another account's notification is not found

Serves: NFR-SEC-01, FR-NOT-06.

The repository reads by `id` and `account_id` together. An id of another account answers
`404 NOTIFICATION_NOT_FOUND` exactly like an unknown id, as for subscriptions, so ids reveal nothing about other
accounts (invariant 1).

- **`403` for another account's notification.** Rejected: it would confirm that the id exists.

### TD-009: Layering, shared request helpers and contract

Serves: NFR-COM-03, NFR-TST-04, NFR-MNT-02.

`notification/notifications/` follows `notification/subscriptions/`: `api.py` (token, validation of every
input, mapping), `service.py` (paging rule, not found, response shape), `repository.py` (SQL). The request
helpers both packages need (`RequestInvalid`, `parse_uuid`, `database_url`, and the `utc` formatter) move from
`notification/subscriptions/` to `notification/api_support.py`, so they exist once. Subscriptions behaviour does
not change and its tests stay as they are.

`notification-v1.yaml` gains `listNotifications`, `getNotification`, `Notification`, `NotificationPage` and the
`NOTIFICATION_NOT_FOUND` response. `Notification.snapshot` is tied to `change_type` with a `oneOf` of five
pairs, each a set of change types and a `$ref` to core's data schema (`trip-event-data-v1`, `disruption-v1`,
`schedule-summary-v1`, `line-v1`, `stop-v1`). A contract test checks that each example's snapshot validates
against the schema of its change type.

- **Copy core's schemas into notification's contract.** Rejected: two copies would drift. The snapshot is
  core's published data, so core's schema is the source.
- **`snapshot` as any object.** Rejected: web would get no checked shape to render.

### TD-010: Each notification records the core event version

Serves: NFR-COM-08, NFR-COM-03, FR-HIS-01.

`notifications.event_version` (`SMALLINT NOT NULL`, `CHECK (event_version >= 1)`) stores the envelope's
`event_version`, and `Notification` returns it as a required field. With `change_type`, it names the data
schema of the snapshot. History is never rewritten (TD-004) and is kept for the life of the account (TD-006).
So when core publishes a breaking change as a new event version (`contracts/README.md`), the v1 notifications
stay next to the new ones, and web (#60) can choose how to render each one from `event_version`. In
`notification-v1.yaml` each snapshot branch is tied to `event_version` 1. Serving v2 snapshots is a
coordinated change: a v2 branch in the contract, the consumer (#42) and delivery (#44) accepting v2, and web
rendering it.

The core owner raised this in the review of #84. The notification owner chose the column over a decision
recorded for later, on 2026-12-08, while `004_notifications` was still off `main`.

- **Record now how v2 will be stored, and add the column with v2.** Rejected: once `004` is on `main` and web
  reads the response, it takes a new migration and a contract change for every client. The old rows would
  also need a default that assumes their version.
- **Infer the version from the snapshot's shape.** Rejected: versions can share most fields, and web would need
  a heuristic instead of a field.
- **Convert old snapshots to the new version.** Rejected: rows cannot be updated (TD-004), and history would
  no longer show what core published at the time.

## Cross-component interactions

- **web → notification (REST, synchronous).** The passenger is looking at the screen and waits for the list
  (NFR-COM-01). Contract: `contracts/openapi/notification-v1.yaml`. Web uses the consultation budget: 200 ms per
  attempt, one retry after 50 ms (`web-app-shell` spec). Both operations are reads, so retries are safe
  (NFR-COM-06). When notification or its database is down, web gets a network error or
  `503 DEPENDENCY_UNAVAILABLE` and shows only the notification screen as unavailable (NFR-AVL-01, NFR-AVL-03).
  Polling interval: #60's, per ADR-007. No operation spans components, so no consistency mechanism is needed
  (NFR-COM-07).
- **core → notification.** No runtime interaction in this change. The contract references core's v1 data
  schemas. A breaking change to one of them needs a new event version anyway (contract rule), and from now on
  also a coordinated change to `notification-v1.yaml`, because stored history keeps v1 snapshots
  (invariant 12). Each notification records its event version (TD-010), and `contracts/README.md` names the
  core data schemas that `notification-v1.yaml` serves.

## Data

Owner: notification. Migration `004_notifications` (with `004_notifications.rollback.sql`), additive.

- `notifications`: `id` UUID primary key (`gen_random_uuid()`), `account_id` UUID, `event_id` UUID (the core
  event), `event_type` text with `CHECK` for the four event types of interest, `change_type` text with `CHECK`
  for the 16 core event types of TD-003, `event_version` smallint with `CHECK (event_version >= 1)` (TD-010),
  `occurred_at` timestamptz, `delivered_at` timestamptz default `now()`,
  `snapshot` jsonb with `CHECK (jsonb_typeof(snapshot) = 'object')`. All columns `NOT NULL`.
  `UNIQUE (account_id, event_id)` (TD-005). Index `(account_id, delivered_at DESC, id DESC)` (TD-007). No
  foreign keys: accounts and the snapshot's resources live in core's database. `REVOKE UPDATE` from
  `notification_app` (TD-004).

Compatibility: the previous release never touches `notifications`, so it keeps working against the migrated
database.

Lifecycle and retention (NFR-DAT-01): created by delivery (#44), never updated, deleted only with the account
(ADR-007, #42). No time limit (TD-006). A notification holds no personal data beyond the account id: snapshots
are core's public network data.

## Risks / Trade-offs

- [`add-subscriptions-and-preferences` is not merged] → ADR-007 merged in #80. The PR states the merge order
  (#81, then this). This branch starts from #81's branch. `main` and #81's later commits reach it through
  merges, never a rebase, so the published history stays as reviewers saw it. Changed while applying: #81
  merged on 2026-12-08 (`d54a1ca`), and `main` is merged here (`3adcde4`).
- [Nothing writes notifications until #44] → In a deployed system both endpoints return an empty history.
  Tests insert rows, and the end-to-end check from a core change to the passenger's list is deferred to #44.
- [The table is designed before #44] → Its columns are the ones ADR-007 fixes. #44 adds anything else with its
  own migration. Because history rows cannot be updated (TD-004), #44 cannot keep a delivery state in them,
  which matches TD-002.
- [Notification's contract now depends on core's v1 data schemas] → Stated in proposal Impact. The core owner
  reviews it, and `contracts/README.md` names those schemas under Versioning.
- [FR-HIS-01 says notifications are retained, ADR-007 deletes them with the account] → Accepted with ADR-007
  (its Consequences). The retention rule is documented in `docs/notification.md`.
- [Snapshots make list pages larger, and their size is not bounded] → At most 100 notifications per page, 20
  by default. The contract examples are 0.2 to 1.2 kB, but no schema bounds a snapshot. `disruption-v1` has no
  `maxItems` on `trip_ids` (about 40 bytes per trip), and a trip lists all its stops. A line-wide disruption
  over several days, with 500 trips, is about 20 kB, so a page of 100 such notifications is about 2 MB. #44
  measures real sizes with delivery. If pages are too large, notification lowers the maximum `limit`, or core
  bounds `trip_ids`, which the core owner offered in the review of #84.

## Migration Plan

1. `adopt-in-app-notifications` merged in #80. Merge `add-subscriptions-and-preferences` (#81) first, then
   this change. Changed while applying: #81 merged on 2026-12-08.
2. Deploy as usual: `notification-migrate` applies `004_notifications`, then the new notification image starts.
3. Rollback: redeploy the previous notification image. It ignores the table, which stays.
   `004_notifications.rollback.sql` drops it and is meant only for disposable databases or an explicitly
   authorised data removal.
