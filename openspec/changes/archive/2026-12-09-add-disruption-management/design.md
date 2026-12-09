# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- `add-core-schema-and-contracts` (archived) fixed the data and the contract:
  - TD-008: disruptions keep the scope the operator declared in `disruption_lines`, `disruption_stops` and
    `disruption_trips`, core applies the effects to trips, and status is derived, so no scheduler is needed;
  - TD-012: events carry snapshots, the event type names the reason, and `cause_disruption_id` links trip events to
    the disruption that caused them;
  - the five operations, `DisruptionInput`, `DisruptionUpdate`, `DisruptionPreview` and the error codes
    `INVALID_DISRUPTION_SCOPE`, `DISRUPTION_CLOSED` and `DISRUPTION_NOT_FOUND` exist in `core-v1.yaml`.
- Migration `007` holds every disruption column; `006` holds `trips.status`, `expected_at`, `not_served` and
  `alternative_stop_id`. `scheduled_at` is written once at generation and never changed.
- `add-schedules-and-trips` (#98): `TripPlanner` in `core/schedules/planner.py` generates, reconciles and
  recomputes trips. Every stop time comes from the pure `stop_times()` in `core/trips/timing.py`, and the planner
  writes one snapshot event per changed trip. Its design reserved a step after `stop_times()` for disruption
  effects. Its lock order (TD-007 there): line `FOR NO KEY UPDATE` for publish and withdraw, line `FOR UPDATE` for a
  line edit, trip `FOR UPDATE` for a capacity override; lines before trips.
- `add-passenger-consultation` (#105): `core/disruptions/` holds the public read, the derived status
  (`derived_status`) and the timetable notice window from `starts_at` to `LEAST(ends_at, resolved_at)`.
- `add-network-management` (#93, latest commits): `share_lock_stops()`, `limit_lock_wait()` with a 100 ms
  `lock_timeout`, and `lock_wait_is_conflict()` turning `LockNotAvailable` into `409 CONCURRENT_CHANGE`. These
  commits are not yet on #98 and #105; the stack is refreshed first (task 1).
- Ticketing's `Idempotency-Key` pattern: repeat with the same request returns the first result, another request
  under the same key answers `409 IDEMPOTENCY_CONFLICT`.

## Goals / Non-Goals

**Goals:**

- One definition of what a trip looks like under its disruptions, used by every path that writes a trip.
- The result never depends on the order in which disruptions, schedule changes and line edits happened.
- No committed state change loses its event, and no retry applies a disruption twice.

**Non-Goals:**

- Storing per-stop effect records with their source disruption. The trip columns hold the result; the disruption
  rows hold the cause; the rebuild joins them.
- Changing any file in `contracts/schemas/` (events and `disruption-v1`). The staff list adds only an OpenAPI page
  wrapper (TD-012).
- Bulk operations over several disruptions in one request.

## Decisions

### TD-001: Effects are rebuilt by one pure function

Serves: FR-DIS-03, FR-DIS-04, FR-DIS-05, FR-INF-07.

New module `core/disruptions/effects.py`, with no HTTP, SQL or clock of its own:

```
apply(trip, planned, stored, disruptions, now) -> TripState(status, stops)

  trip         line_id, trip_id, current status
  planned      stop times from stop_times(): sequence, stop_id, local_minutes, scheduled_at
  stored       the trip's stored stop rows, or none for a new trip
  disruptions  every non-withdrawn disruption that may cover the trip (TD-005)
  now          the injected clock's instant
```

For each stop it starts from `expected_at = scheduled_at`, `not_served = false`, no alternative, then applies the
rules of TD-002 and TD-004, then freezes what has passed (TD-003). The trip's status is `cancelled` when any
cancellation covers it, else `scheduled`.

- Rejected: patching stored values (adding the delay's minutes to the stored `expected_at`). A line edit, a
  withdrawal or a repeated message would then need to know what was already applied. Issue #53 records that a
  recompute would erase or double delays.
- Rejected: putting the step inside `stop_times()`. That function stays pure over the plan (TD-002 of
  `add-schedules-and-trips`), and `scheduled_at` must stay free of effects.

### TD-002: Matching uses the effective window and `scheduled_at`

Serves: FR-DIS-03, FR-DIS-04, FR-DIS-05, FR-DIS-07, NFR-DAT-03.

The effective window W runs from `starts_at` to `LEAST(ends_at, resolved_at)`, open-ended when both are null, and is
empty when `withdrawn_at` is set. This is the same window as the timetable notices (TD-004 of
`add-passenger-consultation`). The bounds are UTC instants, so days crossing midnight or a clock change need no
special case.

| Form | Covers | Test |
|---|---|---|
| cancellation by lines | the whole trip | first stop's `scheduled_at` in `[start, end)` of W |
| diversion | one named stop of a trip of a named line | that stop's `scheduled_at` in `[start, end)` of W |
| cancellation by trips | the whole named trip | first stop's `scheduled_at` before the end of W |
| delay | stops from `delay_from_sequence` of the named trip | each stop's `scheduled_at` before the end of W |

**Named forms ignore the window's start.** Staff name the trip, so the start does not decide whether it is
covered. Otherwise a second delay registered at `07:20` for a stop scheduled at `07:18` but still expected at
`07:28` after an earlier delay would not apply, and a running trip could not be cancelled by name. (A stop
expected at or before now has passed and is frozen anyway, TD-003.) The start still drives the status (`planned`
before it), and the end still ends the effect, which is how resolving a delay removes it from later stops.

- Rejected: matching on `expected_at`. A delay could move a trip into or out of a cancellation, so the result
  would depend on registration order.
- Rejected: the whole run overlapping W for line cancellations. It cancels buses already on the road (decided
  during exploration).

### TD-003: Effects never rewrite what has passed

Serves: FR-HIS-01, NFR-DAT-03, FR-DIS-03.

- A stop has passed when its stored `expected_at` is at or before now. Its stored row is kept as it is.
- A trip has finished when its last stop has passed. Nothing about it changes, including its status.
- A trip that has started but not finished may change status (be cancelled or reinstated) and its unpassed stops.
- When a cancellation is removed from a trip that has not started, the planned stop times are recomputed from the
  line's current stops and travel times, as reinstatement already does (`add-schedules-and-trips`). A started trip
  keeps its stored plan.

- Reconciliation leaves `cancelled` trips alone (TD-005 of `add-schedules-and-trips`), so a cancelled trip may
  belong to a schedule that no longer wins its day, or to a line deactivated meanwhile. When the rebuild would
  turn such a trip, not yet started, back to `scheduled`, it withdraws it instead (`core.trip.withdrawn` with
  `cause_disruption_id`), so lifting a cancellation never runs two schedules on one day. A trip of the winning
  schedule of an active line is reinstated as above. Decided with the core owner on 2026-12-08, instead of changing
  reconciliation in `add-schedules-and-trips`.

This is a separate rule from the planner's "started trips are never changed", which still holds for schedule and
line changes.

### TD-004: Combined disruptions

Serves: FR-DIS-03, FR-DIS-04, FR-DIS-05.

- Delays add. Each stop's shift is the sum of `delay_minutes` of the delays that cover it, so the result does not
  depend on order. Changing a delay means updating it, not registering a second one; the README says so.
- A diversion and a delay touch different columns and combine without a rule.
- A cancellation sets the status and leaves the stop effects computed underneath, so withdrawing it restores the
  right times without a special case.
- Two diversions naming one stop: the one with the later `created_at` wins, then the larger `disruption_id`.
  `created_at` is set from the injected clock, so tests are deterministic. When it is withdrawn or ends, the earlier
  one applies again on unpassed stops.

### TD-005: The planner owns every trip write; disruptions call it

Serves: FR-DIS-01 to FR-DIS-05, FR-NET-06.

`TripPlanner` already loads trips with their departure, computes stop times, writes trips and writes their events.
It gains:

- a `DisruptionReader` store method returning the non-withdrawn disruptions whose `disruption_lines` contain a line
  and whose window can reach a range of instants. Every disruption has its lines filled, including delays and
  cancellations by trips (TD-008 of `add-core-schema-and-contracts`), so one indexed lookup on
  `disruption_lines (line_id)` serves every form. The effects function filters exactly;
- the `effects.apply` step after `stop_times()` in generation, reinstatement and recompute;
- `rebuild(trip_ids, cause_disruption_id, now, correlation_id)`, which the disruption service calls after writing a
  disruption. It recomputes each trip, writes the changed ones and their events.

Trip row writes (status, stop times with `not_served` and `alternative_stop_id`) stay in the planner's store, which
now writes the two effect columns too.

- Rejected: a second trip writer in `core/disruptions/`. Two places would compute and write trips, and the event
  rules would be duplicated.

### TD-006: Which trips a disruption is linked to

Serves: FR-DIS-01, FR-DIS-06, FR-HIS-01.

- On registration, and on an update that moves `ends_at`, `disruption_trips` gains every trip the disruption covers
  that is neither withdrawn nor finished. Generation and reinstatement add new covered trips. Rows are never
  removed, so the list records every trip the disruption ever affected.
- `disruption_lines` holds the named lines, or for named-trip forms the lines of the trips. `disruption_stops`
  holds the diverted stops with their alternative; cancellations and delays have none.
- Preview runs the same validation and matching and returns the three lists without writing. Registration and
  preview share one function, so they cannot disagree.
- A trip linked by generation writes its own `core.trip.scheduled` and no `core.disruption.updated`: the
  disruption's passengers were already notified when it was registered.

### TD-007: Which event each change writes

Serves: FR-DIS-06, FR-NET-06, NFR-REL-02.

- One disruption event per operation, with the disruption snapshot after the change and its derived status;
  `occurred_at` equals its `updated_at`. An update that changes nothing writes nothing.
- One trip event per trip whose rebuilt state differs from the stored one, chosen by comparing the two:

| Change | Event |
|---|---|
| `scheduled` to `cancelled` | `core.trip.cancelled` |
| `cancelled` to `scheduled` | `core.trip.reinstated` |
| `cancelled` to `withdrawn` (schedule lost its day or line deactivated, TD-003) | `core.trip.withdrawn` |
| otherwise, some `expected_at` changed | `core.trip.delayed` |
| otherwise, some `not_served` or `alternative_stop_id` changed | `core.trip.diverted` |

  Removing a delay or diversion gives the same type as applying it. Trip events written by a disruption carry
  `cause_disruption_id`. Generation and recompute keep `core.trip.scheduled`, now with the effects in the snapshot,
  and no cause.

### TD-008: Locks, in one order

Serves: NFR-COM-06, FR-DIS-03, FR-DIS-05.

| Operation | Locks, in order |
|---|---|
| register | lines of the scope `FOR NO KEY UPDATE` in `line_id` order, then check they are active; alternative stops `FOR SHARE`, then check they are active; covered trips `FOR UPDATE` in `trip_id` order |
| update, resolve, withdraw | the disruption `FOR UPDATE`; its lines, alternative stops and trips as above |

- Every write starts with `limit_lock_wait()`; a lock wait that runs out answers `409 CONCURRENT_CHANGE`.
- Lines before trips, as in TD-007 of `add-schedules-and-trips`, so no lock cycle is possible with publications,
  line edits or capacity overrides. `FOR NO KEY UPDATE` makes a registration wait for a publication of the same line
  and the other way round. Without it, a publication could generate trips that a concurrent registration never sees,
  and those trips would miss the disruption.
- For named-trip forms the lines are read from the trips first, then locked, then the trips are read again under
  the lock.

- Rejected: locking only trips. It leaves the publication race above open.
- Rejected: SERIALIZABLE. Every endpoint would need a retry loop.

### TD-009: Idempotent registration

Serves: NFR-COM-06, NFR-REL-01.

- Migration `010` adds `idempotency_key` and `request_hash` to `disruptions`, both nullable, set together, with a
  unique constraint on the key (invariant 4).
- The handler hashes the canonical JSON of the validated body with SHA-256.
- The disruption row is inserted first with `ON CONFLICT (idempotency_key) DO NOTHING`. On conflict the second
  request waits for the first to commit, reads the stored row, and answers `201` with its current snapshot when the
  hash matches, or `409 IDEMPOTENCY_CONFLICT` when it does not.
- Keys are global, not per staff account. `disruptions` does not record its author (FR-HIS-03 is FEAT-CORE-08), and
  clients send random UUIDs.
- Resolve and withdraw need no key (a repeat answers `422 DISRUPTION_CLOSED` and writes nothing), and update sets
  absolute values.

### TD-010: Contract changes are additive

Serves: NFR-COM-03.

`core-v1.yaml`: `x-implemented: true` on the five operations, the optional `Idempotency-Key` header and a
`409` response (`IDEMPOTENCY_CONFLICT`) on registration, `409 CONCURRENT_CHANGE` on registration, update, resolve and
withdraw, `422 INVALID_DISRUPTION_SCOPE` on update, and descriptions stating TD-002 to TD-004. Two new staff reads,
`listAdminDisruptions` and `getAdminDisruption`, with a `DisruptionPage` component (TD-012 to TD-015). No schema,
event or version changes.

### TD-011: The disruption records whether it names its trips

Serves: FR-DIS-04, FR-DIS-01.

A cancellation names either lines and a window or specific trips (TD-008 of `add-core-schema-and-contracts`).
Once stored, the two forms fill the same tables: a cancellation by trips has its trips' lines in
`disruption_lines`, and a cancellation by lines has every trip it covered in `disruption_trips` (TD-006). Yet they
match differently (TD-002): a trip generated later inside the window of a cancellation by lines is cancelled, and
never by a cancellation by trips. So migration `010` adds `disruptions.trips_named BOOLEAN NOT NULL DEFAULT false`:

- true for a delay and for a cancellation by trips, whose `disruption_trips` rows are the trips staff named;
- false for a diversion and for a cancellation by lines, whose `disruption_trips` rows are the trips matched;
- a check enforces true for delays and false for diversions, so only a cancellation can take either value.

The effects function and generation read the form from this column. The contract is unchanged: the form is the
input's `line_ids` or `trip_ids`, and the snapshot keeps both lists.

- Rejected: a `named` flag on each `disruption_trips` row. The form belongs to the disruption, and every read of
  it would need a join.
- Rejected: only cancellations by lines. A single run would need a narrow window, and the contract's `trip_ids` on
  cancellations would be narrowed (decided with the core owner on 2026-12-08).

### TD-012: The staff reads of disruptions belong to this change

Serves: FR-DIS-02, FR-HIS-02, FR-ACC-04, NFR-SEC-01.

Decided in an explore session on 2026-12-09, answering issue #123: the staff list belongs to FEAT-CORE-06, not
FEAT-CORE-08. The staff screens (#61) need it to pick a disruption to update, resolve or withdraw; it implements
FR-DIS-02's "resolved disruptions remain available as history", which this change already claims; and it reuses
`core/disruptions/` (the public read and `derived_status`). FEAT-CORE-08 answers #124 with option (b), staff reads
per resource, and this list is the one for disruptions.

- `GET /api/v1/admin/disruptions` (`listAdminDisruptions`) and `GET /api/v1/admin/disruptions/{disruption_id}`
  (`getAdminDisruption`), next to the existing staff operations, with `security: [{bearerAuth: [staff]}]` like them
  rather than the `x-role` extension #123 names.
- Items are `disruption-v1` snapshots as they are; they carry `updated_at`. A new OpenAPI component
  `DisruptionPage` (`items`, `next_cursor`) wraps them, as `TripPage` does for trips.
- Filters `status` (TD-014), `line_id`, `stop_id`, `from` and `until` (TD-013), all optional and combined.
  `line_id` and `stop_id` use the public list's predicate, kept as one SQL fragment shared by both queries: a stop
  matches a disruption naming it, or one naming no stops whose line, active, serves it.
- Pages work as in `GET /api/v1/trips`: an opaque, versioned cursor and `limit` from 1 to 500, default 100, with the
  cursor format shared rather than copied. The keyset is `(starts_at, disruption_id)`, both descending: staff look
  for recent disruptions first, and `starts_at` never changes (`DisruptionUpdate` has no such field), so a
  disruption keeps its place while staff page and others resolve or edit it.

- Rejected: leaving the list to FEAT-CORE-08, as first planned. The screens to update, resolve and withdraw would
  have nothing to pick from.
- Rejected: ordering by `updated_at`, as `listTrips` does. A disruption resolved while staff page would move and
  appear twice.
- Rejected: one core activity endpoint across trips and disruptions (#124 option a), decided for FEAT-CORE-08.

### TD-013: A disruption is in a period when its window overlaps it

Serves: FR-DIS-02, FR-HIS-02, NFR-DAT-03.

The window starts at `starts_at` and ends at the earliest set value of `ends_at`, `resolved_at` and
`withdrawn_at`; it is open-ended when none is set. A disruption is listed when the window overlaps `[from, until)`.
A missing bound leaves that side open.

When the end is at or before `starts_at` (withdrawn or resolved before it started), the window shrinks to the
instant `starts_at`: the disruption is listed in the period that holds its `starts_at`, where staff look for what
was planned, and not in the period of its withdrawal. One predicate covers both cases:

```
starts_at < until AND (starts_at >= from OR LEAST(ends_at, resolved_at, withdrawn_at) > from)
```

with a missing bound dropping its comparison and `LEAST` ignoring nulls (all null means open-ended). For a window
that ends after it starts, this is the usual overlap test. `from` must be before `until`: an empty `[t, t)` would
otherwise list the disruptions covering the instant `t`, so it answers `400`, as registration rejects `ends_at` at or
before `starts_at`. The bounds are UTC instants, so a period of a Lisbon day that has 23 or 25 hours, or one crossing
midnight, needs no special case: the client sends that day's UTC bounds.

- Rejected: the effective window of TD-002. It is empty once withdrawn, so withdrawn disruptions would vanish from
  history.
- Rejected: the declared window alone (`starts_at` to `ends_at`). An open-ended disruption resolved early would
  appear in every later period.
- Rejected: also matching `updated_at` in the period, for #124's "changed in the period". `updated_at` holds only the
  last change, so it cannot answer that for earlier ones; the trail of changes and their authors is FR-HIS-03,
  FEAT-CORE-08.

### TD-014: Status comes from `derived_status`, and the filter mirrors it

Serves: FR-DIS-02, FR-DIS-07.

Each item's status is `derived_status(item, now)` from `core/disruptions/service.py`, as in the public read, with
`now` from the injected clock. The `status` filter has to run in SQL for pages to work, so it is an SQL predicate
written to mirror `derived_status` in the same order, with the same `now`: `withdrawn` when `withdrawn_at` is set;
`resolved` when not withdrawn and `resolved_at` is set or `ends_at` is at or before now; `planned` when open and
`starts_at` is after now; `active` otherwise. A parity test lists each status at the boundary instants (`now` equal
to `starts_at`, `now` equal to `ends_at`) and checks that every item's derived status equals the filter.

- Rejected: filtering in Python after the read. Pages would come back short or empty while more rows remain, and
  `limit` would no longer bound the scan.
- Rejected: a stored status. Status is derived so no scheduler is needed (TD-008 of `add-core-schema-and-contracts`).

### TD-015: Bad filters answer 400, not 422

Serves: NFR-SEC-01, FR-HIS-02.

An unknown `status`, a malformed id or instant, a cursor core did not issue, a `limit` out of range, and a `from`
not before `until` answer `400 VALIDATION_ERROR`. The project convention keeps `422` for business rules, and a
reversed range is malformed input; `listTrips` answers `400` when `service_day_from` is after `service_day_to`.
Issues #123 and #124 ask for `422`; this deviation is to be answered on #123. Authentication and role are checked
before the query string is parsed (invariant 2), so an anonymous caller with a bad filter gets `401`.

### Interactions across components

| Interaction | Mode | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| staff client -> core, five operations | synchronous REST: staff need the result and the error code (NFR-COM-04) | `contracts/openapi/core-v1.yaml` | core: 150 ms statement timeout, 100 ms lock wait, 2 s connect timeout; staff clients retry only with the same `Idempotency-Key` | `503 DEPENDENCY_UNAVAILABLE`, nothing stored | `Idempotency-Key` on register; resolve and withdraw answer `422` on repeat; update is absolute | one core transaction holds the disruption, trips and outbox rows |
| staff client -> core, list and read of disruptions | synchronous REST: staff screens show the result (NFR-COM-04) | `contracts/openapi/core-v1.yaml` | consultation: 200 ms per attempt, 1 retry; core: 150 ms statement timeout | `503 DEPENDENCY_UNAVAILABLE` | read-only, safe to retry | one read statement per page; pages stay ordered because `starts_at` never changes (TD-012) |
| core -> broker -> ticketing, notification | asynchronous events through the outbox: consumers must not block staff writes (NFR-COM-04) | `contracts/events/core.disruption.*-v1`, `core.trip.*-v1` | the existing outbox publisher's retries | events wait in the outbox (NFR-REL-02) | consumers deduplicate on `event_id` and keep the newest `updated_at` | snapshots plus `updated_at` ordering (TD-012 of `add-core-schema-and-contracts`) |

No new path is added.

### Data

- Owner: core. Migration `010_disruption_registration.sql` adds two nullable columns with a unique constraint
  (TD-009) and `trips_named` with a default (TD-011); the previous release ignores them. Its rollback script drops
  them.
- Lifecycle: disruptions are never deleted; resolved and withdrawn ones stay as history (TD-016 of
  `add-core-schema-and-contracts`). `disruption_trips` only grows.
- The staff reads add no migration and no index: disruptions are entered by staff, so there are few rows, and the
  ordered scan stays small.

## Risks / Trade-offs

- [`delay_from_sequence` is a sequence number. A line edit that inserts a stop before it moves the delay one stop
  earlier] → Accepted: the contract names a sequence, and the rebuild applies the record as stored. The README tells
  staff to withdraw and register again after such an edit.
- [A long open-ended line cancellation covers every generated trip, so registration can write thousands of trips and
  events] → Writes are chunked like the planner's, so each statement stays inside the statement timeout. A
  registration test at nominal volume (one line, 90 days) records the time in `review.md`.
- [A registration waits behind a large publication of the same line and answers `409 CONCURRENT_CHANGE`] → Staff
  retry with the same `Idempotency-Key`, which is safe.
- [Named-trip forms ignore the window's start (TD-002)] → A delay with a future `starts_at` already shifts the
  trip. That is intended: the start only sets the displayed status.
- [Notification receives trip events from core for the first time, possibly in bursts] → The queues and the
  consumer's deduplication exist. Volume is bounded by the trips of the lines named.
- [The base branches are still open (#93, #98, #105), and #93 has commits the others lack] → Task 1 refreshes the
  stack. This branch is rebased as each base merges, and archives after them.
- [Items in the staff list carry every linked trip id, and a long line cancellation links thousands] → Accepted:
  `limit` bounds the page, and the snapshot stays the one schema clients know.
- [The `stop_id` filter shares the public predicate, which reaches a disruption naming no stops through its
  lines' current stops and active status (TD-012). A line-wide disruption of a line deactivated or edited later is
  found by `line_id` but may be missed by `stop_id`] → Accepted: one predicate for both lists. Staff find such a
  disruption by its line or its period.

## Migration Plan

1. Refresh the stack: merge the latest `feat/add-network-management` into `feat/add-schedules-and-trips` and
   `feat/add-passenger-consultation`, then into this branch.
2. Update `core-v1.yaml` and the contract tests.
3. Deploy core. Migration `010` runs on start; it only adds columns.
4. Verify with `GET /version`, a preview and a registration of a test disruption on the development environment,
   then withdraw it and find it with `status=withdrawn` in `GET /api/v1/admin/disruptions`.

Rollback: redeploy the previous core image, then run the `010` rollback script. Disruptions and trip effects
already written stay valid for the previous release, which reads them. Its planner does not re-apply effects, so a
line edit made after the rollback would reset expected times; staff re-register delays in that case.
