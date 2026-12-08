# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- `004_network.sql` (on `main`, so not editable) has `stops`, `lines` and `line_stops (line_id, sequence,
  stop_id)` without travel times. `lines_code_key UNIQUE (code)` is case-sensitive; stop coordinates are
  nullable; names and codes are only checked to be non-blank.
- Schedules copy the line's sequence into `schedule_stops` when created and carry an `outdated` flag (TD-005 of
  `add-core-schema-and-contracts`). Trips are materialised with UTC `scheduled_at` and `expected_at` per stop;
  diversions set `not_served` and `alternative_stop_id` on trip stops (TD-008 of that change). The exploration
  for FEAT-CORE-04 (#51) replaced this schedule model: schedules will hold only departure times, and a trip's
  stop times are its departure plus the line's travel times (TD-008 below). FEAT-CORE-04 builds that; nothing on
  `main` writes schedules yet.
- `core-v1.yaml` specifies the six admin operations (`x-feature: FEAT-CORE-03`). Event schemas for
  `core.stop.*` and `core.line.*` exist; `core/messaging.py` already routes them to notification only.
- FEAT-CORE-02 provides `require_auth("staff")` and `Outbox.append` on the caller's connection. Core follows
  handler -> service -> repository per module (`core/trips/`, `core/accounts/`) and injects its clock.

## Goals / Non-Goals

**Goals:**

- Every network consistency rule the database can express on its own is a constraint; the others (a line's
  stops are active, travel times never decrease along a sequence) are enforced by the service and hold under
  concurrent requests.
- This change writes no schedule, trip or stop time. How a line edit reaches future trips is FEAT-CORE-04's
  (TD-008); past trips are never rewritten.
- Each committed change has exactly one event in the outbox; retries and no-op requests add none.

**Non-Goals:**

- Versioned or effective-dated names and coordinates. Trips, tickets and validations refer to stops and lines by
  id and show their current names when read; a line's code never changes (TD-011), so the code they ran under is
  the code they show. Past trips keep their own stop ids and times in `trip_stop_times`, so they need no history of
  sequences or travel times either. To be agreed with the team on #50.
- Recomputing trips after a line edit: FEAT-CORE-04 (TD-008).
- Pagination or search on the admin lists: the network has hundreds of stops at most.
- Audit trail of who changed what (FEAT-CORE-08).

## Decisions

### TD-001: Deactivation is permanent retirement

Serves: FR-NET-01, FR-NET-02, FR-NET-07.

Deactivation means the stop or line has left the network for good (a stop demolished, a line discontinued).
There is no reactivation, and an update of a deactivated stop or line is rejected with `422 STOP_NOT_ACTIVE` or
`422 LINE_NOT_ACTIVE`. A temporary closure is a diversion (FEAT-CORE-06): the stop stays active and its trips get
`not_served` and an alternative stop for the disruption's window. Repeating a deactivation returns `200` with
the current snapshot and writes no event, so a client retry is safe.

- Rejected: deactivated items stay editable. Changes nothing passengers see, emits events for retired data, and
  lets a retired stop's name drift away from what its last trips showed.
- Rejected: reversible deactivation (`/reactivation`). Duplicates what a diversion already expresses, and adds two
  endpoints, two event types and a notification binding.

### TD-002: Lines in use cannot be deactivated

Serves: FR-NET-02, FR-NET-05, FR-NET-07.

`deactivateLine` returns `422 LINE_IN_USE` while the line is in use (TD-003). Staff withdraw its schedules first
(FEAT-CORE-04), which withdraws the trips through the one path that already reconciles trips and emits trip
events. Schedule planning happens outside the system and is its source of truth, so core never withdraws or
generates schedules on its own.

- Rejected: cascade. Deactivation would withdraw schedules and trips itself, duplicating FEAT-CORE-04's logic
  before it exists and removing trips passengers hold tickets for as a side effect.
- Rejected: deactivate and keep the trips. Passengers would see trips of a line that no longer exists.

### TD-003: "In use" is decided by active lines and trips still to run

Serves: FR-NET-01, FR-NET-02, FR-NET-05, NFR-DAT-03.

- A **stop** is in use while it is in the sequence of an active line, or while a trip with status `scheduled`
  still has a stop time at it, or naming it as `alternative_stop_id`, with `expected_at >= now`, or while a
  disruption that is neither resolved nor withdrawn, and whose `ends_at` is unset or after `now`, names it as an
  alternative stop in `disruption_stops`.
- A **line** is in use while one of its trips with status `scheduled` has a stop time with `expected_at >= now`.

`now` is the injected clock. Comparing UTC instants instead of service days covers trips that run past midnight
(service day `2026-12-07`, stop at `24:35`) and daylight-saving changes without special cases. The stop check
uses the existing index `trip_stop_times_stop_expected_idx (stop_id, expected_at)`.

- Rejected: trips only, as the contract text said. An active line without a published schedule could keep a
  deactivated stop, and the trips of its next schedule would be generated with it.
- Rejected: `service_day >= today`. A trip of yesterday's service day still running after midnight would not
  count.
- Rejected: only stops on active lines count for alternatives. An alternative stop is usually off the diverted
  line, often on no line at all.
- Rejected: only trips count for alternatives. Trips generated later pick up diversions already registered
  (TD-008 of `add-core-schema-and-contracts`), so a planned diversion for a period without trips yet would hand
  a deactivated stop to the trips of the next published schedule.

### TD-004: Repeated stops in a sequence

Serves: FR-NET-02, FR-NET-05.

A sequence naming the same stop twice in a row is rejected with `400 VALIDATION_ERROR`. Non-adjacent repeats are
accepted, because circular (`A,B,C,A`) and out-and-back (`A,B,C,B,D`) lines exist; stop times are keyed by
sequence number, so a repeated stop is unambiguous. Asking staff to confirm a repeat is a client concern: the
note for FEAT-WEB-06 (#61) is to warn before saving.

- Rejected: reject every repeat. Rules out circular lines.
- Rejected: an `allow_repeated_stops` confirmation flag in the API. Moves a UI dialog into the contract; a
  repeat is valid data either way.

### TD-005: Case-insensitive line codes and trimmed text in the database

Serves: FR-NET-05, NFR-ARC-04.

Migration `008` adds `CREATE UNIQUE INDEX lines_code_lower_key ON lines (lower(code))` and CHECK constraints
`code = btrim(code)` and `name = btrim(name)` on `lines` and `name = btrim(name)` on `stops`. The handler trims
input first, so staff never see an error for surrounding spaces; the constraints stop any other writer. The
code is stored as entered ("15E") and compared without case. A unique violation is mapped to `409
LINE_CODE_TAKEN`, so concurrent creates need no pre-check. `lines_code_key` stays: dropping it would be a removal
for a later release, and it rejects nothing the new index allows.

- Rejected: `citext` column. Changes the column type and adds an extension for the same result.
- Rejected: normalise codes to upper case. Changes what staff typed.
- Rejected: case-insensitive check in the service only. Any other writer, or two concurrent requests, would get
  past it.

### TD-006: Stop coordinates are required

Serves: FR-NET-01, FR-NET-05, NFR-COM-08.

Migration `008` sets `latitude` and `longitude` `NOT NULL`. `StopInput` requires both, and the Stop snapshot
`stop-v2.schema.json` drops `null`. Narrowing a response field is backward-compatible for consumers. Narrowing the
request is not, but no client creates stops yet, so it is coordinated in this change instead of versioning the
operation; the notification and web owners are informed. For events the narrowed snapshot is a breaking change, so
`core.stop.*` moves to `event_version` 2 and `stop-v1` stays unchanged (TD-013).

- Rejected: both or neither. Every stop needs a position for the staff and passenger screens.
- Rejected: keep coordinates optional. Same reason.

### TD-007: Row locks for rules across tables

Serves: FR-NET-05, NFR-REL-03.

"A line's stops are active" spans `stops` and `line_stops`, so no single constraint expresses it. Under READ
COMMITTED, a stop deactivation and a line write can both pass their checks and both commit. Locks order them:

| Operation                          | Lock                                                             |
|------------------------------------|------------------------------------------------------------------|
| create or update a line            | `FOR UPDATE` on the line (update); `FOR SHARE` on every stop of the new sequence, then check they are active |
| deactivate a stop                  | `FOR UPDATE` on the stop, then check TD-003                      |
| deactivate a line                  | `FOR UPDATE` on the line, then check TD-003                      |
| publish a schedule (FEAT-CORE-04)  | `FOR SHARE` on the line, then check it is active                 |
| register or update a diversion (FEAT-CORE-06) | `FOR SHARE` on every alternative stop, then check they are active |

Whichever transaction locks first wins; the other waits, then re-checks against committed data and gets
`STOP_IN_USE` or `STOP_NOT_ACTIVE`. `FOR SHARE` lets line writes that use the same stop run side by side.
Deactivation locks one row, so no lock cycle is possible. Two edits of one line run one after the other; the
last write wins. A wait longer than the lock timeout ends with `409 CONCURRENT_CHANGE` and changes nothing
(TD-012).

- Rejected: SERIALIZABLE isolation. Correct, but every endpoint needs a retry loop for serialization failures.
- Rejected: a trigger. Hides a business rule in SQL, away from the service tests.
- Rejected: optimistic locking with `If-Match`. The project requires it only for tickets and occupancy; it can be
  added later without changing these rules.

### TD-008: Line stops carry travel times

Serves: FR-NET-02, FR-NET-05, FR-NET-07.

Each stop of a line holds `travel_minutes`, the minutes from the line's first stop. Decided in the exploration
for FEAT-CORE-04 (#51): schedules will hold only departure times, and a trip's stop times are its departure plus
the line's travel times. A line change then flows into schedules: FEAT-CORE-04 recomputes future trips that have
not started, and trips already running or past keep their stop times (FR-NET-07). This change only stores and
validates the travel times. It writes no schedule or trip.

- **Input.** `LineInput` and `LineUpdate` take `stops: [{stop_id, travel_minutes}]` instead of `stop_ids`; the
  stops of the Line snapshot `line-v2.schema.json` gain a required `travel_minutes`. No client sends lines yet, so
  the new input is coordinated in this change, as with stop coordinates (TD-006). The `core.line.*` events move to
  `event_version` 2 and `line-v1` stays unchanged (TD-013).
- **Rule.** `travel_minutes` is an integer (not a decimal, string or boolean) from `0` to `1440`. The first stop
  has `0`, and each later stop has at least the previous stop's value. Equal values are allowed: two stops reached in the same minute.
  A repeated stop on a circular line has its own value at each sequence number. Anything else is `400
  VALIDATION_ERROR`.
- **Upper bound.** At most `1440` (24 hours), decided in the exploration for FEAT-CORE-04 (#51) together with
  departures limited to `00:00`-`23:59` of the service day. Departure plus travel time then never exceeds `47:59`,
  the bound of `trip_stop_times.local_minutes` (`0`-`2879`) in `006_trips.sql`, so every trip of a valid line with
  a valid departure can be stored. `1440` is the largest bound that gives this guarantee.
- **Where it holds.** Migration `008` adds `line_stops.travel_minutes INTEGER NOT NULL` with `CHECK (travel_minutes
  BETWEEN 0 AND 1440)` named `line_stops_travel_minutes_check`, the part a row can check; the rollback drops it by
  that name. The ordering spans rows, so the service enforces it. A line's stops are written
  in one transaction, of a new line or under the line's `FOR UPDATE` lock (TD-007), so no concurrent write can
  break the order.
- **Events.** A change of travel times only is an update: `line_stops` is replaced and one `core.line.updated` is
  written. The no-op comparison (TD-009) includes the travel times.

- Rejected: schedules with a time at every stop, marked outdated when the line's sequence changes (the earlier
  TD-008 of this change, built on TD-005 of `add-core-schema-and-contracts`). Such a schedule cannot absorb a new
  stop, so a line edit could only flag schedules for staff to rebuild by hand, never flow into them.
- Rejected: minutes from the previous stop. Holds the same information, but every stop time would need a running
  sum, and a timetable states minutes from the start of the trip.
- Rejected: no upper bound, leaving the `47:59` check to FEAT-CORE-04. Staff would find out about a wrong travel
  time only when publishing a schedule, through a database constraint error, far from the line edit that caused it.
- Rejected: a tighter bound, such as 4 hours for a realistic bus line. No requirement gives a number, so it would
  be a guess, and `1440` already guarantees the trip fits.
- Rejected: the ordering rule as a constraint trigger. Hides a business rule in SQL, away from the service tests
  (as in TD-007).

### TD-009: One snapshot event per committed change

Serves: FR-NET-06, NFR-REL-02.

Each create, update or deactivation appends one `core.stop.*` or `core.line.*` event with the full Stop or Line
snapshot through `Outbox.append`, in the same transaction as the change. An update that changes nothing (for a
line: name, and stops with their travel times; the code cannot change, TD-011) and a repeated deactivation return `200` with the current
snapshot, leave `updated_at` alone and append nothing.
Publishing stays with FEAT-CORE-07.

- Rejected: events written by FEAT-CORE-07 later. Every service would be reopened, and changes made before then
  would have no events.
- Rejected: an event for every request. Retries and no-ops would notify passengers of changes that did not
  happen.

### TD-010: Separate staff lists

Serves: FR-NET-01, FR-NET-02, NFR-SEC-01.

`GET /api/v1/admin/stops` (ordered by name) and `GET /api/v1/admin/lines` (ordered by code) require the staff
role, take an optional `status` (`active` or `deactivated`) and return all matching items with the existing Stop
and Line schemas.

- Rejected: a `status` parameter on the public lists. Passengers could list retired stops and the public
  endpoints would need role checks.
- Rejected: implement the public lists here. Moves FEAT-CORE-05's scope and still hides deactivated items.

### TD-011: A line's code is fixed at creation

Serves: FR-NET-02, FR-NET-07.

`LineUpdate` has no `code`, so a `PATCH` naming it is rejected as an unknown field with `400 VALIDATION_ERROR` and
changes nothing. Trips, tickets and validations refer to a line by id and show its code when read; a code that
never changes keeps every past trip, ticket and validation showing the code it was sold and run under. Codes stay
unique across deactivated lines (TD-005), so a code names one line for good. A line that needs another code is a
new line: staff create it, move its schedules (FEAT-CORE-04), then deactivate the old one. Line names, stop names
and coordinates stay editable: they describe the same line or place, and past records show their current values.
There is no database rule: making a column immutable needs a trigger (rejected as in TD-007), and core has no other
writer of `lines.code`.

- Rejected: stable ids only, codes editable. A past ticket of line `15E` would show another code after a rename.
- Rejected: effective-dated codes and names, a history table resolved at read time. Every read of trips, tickets
  and validations would join the history, for a Should requirement that the code alone already answers.
- Rejected: fix stop names too. Correcting a typo or following an official renaming would need a new stop and
  every line that serves it to be edited.

### TD-012: A lock wait that runs out answers 409

Serves: NFR-REL-03, FR-NET-05.

The five network writes that lock rows (`updateStop`, `deactivateStop`, `createLine`, `updateLine`,
`deactivateLine`) start their transaction with `SET LOCAL lock_timeout = '100ms'`, below core's
`statement_timeout` of 150 ms. A lock wait that runs out raises `LockNotAvailable` (SQLSTATE `55P03`); the network
repository turns it into a `ConcurrentChange` domain error inside the connection block, before `core/database.py`
would wrap every `OperationalError` as `DependencyUnavailable`, and the handler answers `409 CONCURRENT_CHANGE`.
The transaction rolls back, so nothing changes. A statement that is slow for any other reason still reaches
`statement_timeout` and answers `503 DEPENDENCY_UNAVAILABLE`. A retry is safe: nothing was committed, and
deactivations are idempotent. `createStop` locks nothing. Two creates of the same code wait on the unique index;
the second answers `409 LINE_CODE_TAKEN`, or `409 CONCURRENT_CHANGE` if the first holds its insert longer than the
timeout.

- Rejected: keep `503`. Tells the client the database is down when another staff member is editing the same item.
- Rejected: map `QueryCanceled` (statement timeout) to `409`. It cannot tell a lock wait from a slow query or a
  struggling database.
- Rejected: change the mapping for all of core in `core/database.py`. Other modules own their concurrency rules
  (tickets and occupancy use constraints or optimistic locking).

### TD-013: Network events move to `event_version` 2

Serves: FR-NET-06, NFR-COM-08.

The Stop and Line snapshots change in ways `contracts/README.md` (Versioning) calls breaking: coordinates become
required numbers (TD-006) and line stops require `travel_minutes` (TD-008). The event compatibility gate added by
#102 compares every event schema, and the data schemas it references, with the pull request base, and refuses a
breaking change under an unchanged `event_version` as well as a removed version. So:

- `schemas/stop-v1.schema.json`, `schemas/line-v1.schema.json` and the six v1 event schemas of `core.stop.*` and
  `core.line.*` stay exactly as they are on `main`.
- New `schemas/stop-v2.schema.json` (coordinates required) and `schemas/line-v2.schema.json` (stops require
  `travel_minutes`, an integer from `0` to `1440`) carry the snapshots core produces.
- New `events/core.stop.{created,updated,deactivated}-v2.schema.json` and
  `events/core.line.{created,updated,deactivated}-v2.schema.json` reference them, with the same `x-consumers` and
  `x-queues` as v1 and one example each.
- The stop and line responses of `core-v1.yaml` reference the v2 data schemas. Narrowing a response is compatible
  for HTTP clients, so the path stays `/api/v1`.
- Core writes every network event with `event_version` 2. `platform_common.events.event_envelope` gains an
  `event_version` argument that defaults to `1`, so other producers are unchanged.
- The v1 schemas stay until notification has moved, as `contracts/README.md` requires; core never writes a v1
  network event. Removing them is a later change agreed with notification.
- Notification validates `core.stop.*` and `core.line.*` v2 before core's outbox relay (FEAT-CORE-07) publishes
  network events: its worker (#86) keeps one validator per event type and version, and its contract (#84) refers to
  `line-v2` and `stop-v2`. Raised by the notification owner on #93.

- Rejected: keep v1 with a recorded exception for events never published. No consumer has seen a v1 network event,
  but the exception changes #102's rule for one case and needs its owner's agreement, and an exception list weakens
  the gate for every later change.
- Rejected: an additive v1 change (coordinates stay nullable, `travel_minutes` optional). Passes the gate, but the
  schema would promise less than core sends, and consumers could not rely on travel times.
- Rejected: v2 event schemas that reference `stop-v1` and `line-v1` changed in place. The v1 event schemas
  reference the same data schemas, so the gate still fails.

### Interactions across components

| Interaction                                   | Mode, and why                                                     | Contract                                         | Timeout / retries                                 | Dependency down                                       | Duplicates                                                         | Consistency                                       |
|-----------------------------------------------|-------------------------------------------------------------------|--------------------------------------------------|---------------------------------------------------|-------------------------------------------------------|--------------------------------------------------------------------|---------------------------------------------------|
| core -> broker -> notification: network events | async: notification must not slow down or block staff edits (NFR-COM-04) | `contracts/events/core.stop.*-v2`, `core.line.*-v2` (TD-013) | relay retries from the outbox (FEAT-CORE-07)     | broker down: events wait in the outbox; staff edits succeed | no event for no-ops or repeated deactivations; consumers dedupe on `event_id` and ignore stale `updated_at` | outbox row in the change's transaction (invariant 6) |
| web -> core: admin endpoints                  | sync: staff need the result to continue                           | `contracts/openapi/core-v1.yaml`                 | client retries on `409 CONCURRENT_CHANGE`         | core database down: `503 DEPENDENCY_UNAVAILABLE`      | deactivation idempotent; create is not retried by the client      | single database transaction                      |

### Data

Owned by core. Lifecycle and retention are unchanged from TD-016 of `add-core-schema-and-contracts`: stops,
lines and `line_stops` are active or deactivated, never deleted; `line_stops` holds only the current sequence
with its travel times. Migration `008` is additive for the previous release, which never writes stops, lines or
`line_stops`, so `travel_minutes` needs no backfill. This change no longer writes `schedules.outdated`; whether it
and `schedule_stops` stay is decided in FEAT-CORE-04, and dropping them would be a later-release removal.

## Risks / Trade-offs

- [Requiring coordinates is a stricter request contract] → No client creates stops yet; web and notification
  owners are informed in the PR.
- [Renaming a stop or a line's name shows on past trips, tickets and validations] → Accepted: names describe the
  same place or line, and the code they ran under never changes (TD-011). To be agreed with the team on #50.
- [A `100ms` lock timeout fails a write that waits behind a slow edit] → Network writes are short single
  transactions; the client retries on `409 CONCURRENT_CHANGE` (TD-012).
- [`lower()` follows the database collation for non-ASCII codes] → Line codes are short ASCII in practice;
  an integration test covers `15E` against `15e`.
- [A stop deactivation waits while a line write holding `FOR SHARE` on it is open] → Line writes are single short
  transactions; no remote call happens inside them.
- [Snapshots in `core.stop.*` and `core.line.*` change shape: non-nullable coordinates, `travel_minutes` on line
  stops] → They are v2 events with new `stop-v2` and `line-v2` data schemas, and v1 stays unchanged (TD-013).
  Notification accepts v2 before core's outbox relay (FEAT-CORE-07) publishes them.
- [The `47:59` guarantee of TD-008 also needs departures within `00:00`-`23:59`] → FEAT-CORE-04 enforces that
  range, decided in the same exploration and noted on #51. The stop time constraint of `006_trips.sql` still
  rejects any stop time past `47:59`.
- [FEAT-CORE-04 changes rules recorded for `platform-foundation`: `scheduled_at` of future, unstarted trips will
  change after a line edit] → Recorded in this proposal's Impact, to be noted on #51.
- [FEAT-CORE-04 forgets the line lock when publishing, or FEAT-CORE-06 the alternative stop lock] → Recorded in
  this proposal's Impact, to be noted on their issues (#51, #53).

## Migration Plan

1. Update `core-v1.yaml`, add `stop-v2.schema.json`, `line-v2.schema.json` and the v2 network event schemas
   (TD-013), and the contract tests first.
2. Add migration `008` with its rollback file; prove it on an empty and on an already-migrated database, and
   prove that the rollback refuses while a line has stops.
3. Deploy core; the migrate step applies `008` before core starts.

Rollback: redeploy the previous core image and keep `008` applied. The previous release never writes stops,
lines or `line_stops`, and it reads nothing `008` changes, so it runs unchanged on the new schema. `008`'s
rollback drops the index, the constraints and `travel_minutes`. It refuses with an error and changes nothing
while any line has a stop sequence, because dropping the column would discard travel times that cannot be
recovered, and applying `008` again would then fail on `NOT NULL`. On a database with stops but no line stops
it rolls back and re-applies cleanly.
