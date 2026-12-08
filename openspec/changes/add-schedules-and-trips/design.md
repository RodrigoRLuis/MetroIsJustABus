# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- `005_schedules.sql` and `006_trips.sql` are on `main`, so they cannot be edited.
  - `schedules` has the lifecycle columns and the exclusion constraint that stops two published schedules of one
    line with equal priority from sharing a day (TD-004 of `add-core-schema-and-contracts`).
  - `schedule_trips` holds only a capacity. Its stop times are in `schedule_trip_stop_times`, which refers to the
    copied sequence in `schedule_stops`.
  - `trips` has `UNIQUE (schedule_trip_id, service_day)`. `trip_stop_times` stores `local_minutes` (`0`-`2879`),
    `scheduled_at` and `expected_at`. A comment there says `scheduled_at` is never changed.
- `add-network-management` (FEAT-CORE-03, archived before this change):
  - gives `line_stops` a `travel_minutes` of `0`-`1440` that never decreases along the sequence;
  - locks the line `FOR UPDATE` in `update_line`, and the stops of a new sequence `FOR SHARE`;
  - guarantees that an active line never holds a deactivated stop;
  - leaves its TD-007 row for this change: publishing locks the line and checks that it is active.
- Nothing on `main` or in FEAT-CORE-03 writes schedules or trips. Only `testsupport/core_seed.py` does, for tests.
  Core has no periodic job; FEAT-CORE-07 adds the outbox relay loop.
- Core modules follow handler -> service -> repository (`core/network/`, `core/trips/`). They inject the clock
  and write events with `Outbox.append` on the request's connection.

## Goals / Non-Goals

**Goals:**

- One function computes stop times, and generation, recompute and reinstatement all use it, so a trip's times
  never depend on which path produced it.
- Every trip that has not started matches the line's committed stops and travel times and the winning schedule of
  its day, also under concurrent publications and line edits.
- Each committed change has its events in the outbox. Retries and no-ops add none.

**Non-Goals:**

- Applying disruptions during generation, recompute or reinstatement: FEAT-CORE-06 adds that to the same function.
- Dropping `schedule_stops`, `schedule_trip_stop_times` and `schedules.outdated`: a later release.
- Performance tuning of large publications beyond one transaction per request (see Risks).

## Decisions

### TD-001: A template trip is a departure; stop times are computed

Serves: FR-NET-03, FR-NET-05, FR-NET-07.

Migration `009` adds `schedule_trips.departure_minutes INTEGER NOT NULL` with `CHECK (departure_minutes BETWEEN
0 AND 1439)`. The value is minutes after the service day's local midnight, the unit of `local_minutes` and
`travel_minutes`; the contract shows it as `"HH:MM"`. A stop's local time is `departure_minutes +
travel_minutes`, at most `1439 + 1440 = 2879` (`47:59`), so every valid template trip on every valid line fits
`trip_stop_times`. No template stop times are stored: the timetable (FEAT-CORE-05) and `getSchedule` compute
them from the line's current travel times.

`schedule_stops`, `schedule_trip_stop_times` and `schedules.outdated` are no longer written or read. They stay
until a later release drops them, because migrations add first and remove later. `testsupport/core_seed.py`
stops writing them.

- Rejected: a time at every stop of every template trip, as in `005`. A line edit could only mark such schedules
  `outdated`, never flow into them (TD-008 of `add-network-management`).
- Rejected: naming the column `departure`. It is an integer, and the other minute columns name their unit.
- Rejected: `TIME` for the departure. Departures are below `24:00`, so it would fit, but stop times computed from
  it still need integer minutes past `24:00`. One representation avoids conversions.

### TD-002: One stop-time function, with Lisbon's rules

Serves: FR-NET-03, NFR-DAT-03.

`stop_times(service_day, departure_minutes, line_stops)` is pure, in `core/trips/timing.py`. For each line stop
it returns `sequence`, `stop_id`, `local_minutes` and `scheduled_at`. The wall-clock time is
`service_day 00:00 + local_minutes` as a naive local date and time, which may fall on the next day. It is placed in
`Europe/Lisbon` by the rules of TD-006 of `add-core-schema-and-contracts`:

- A time that occurs twice, when clocks go back, takes its first occurrence (`fold=0`).
- A time that does not exist, when clocks go forward, maps to the instant of the change. `zoneinfo` alone would
  map `01:15` on `2027-03-28` to `01:15Z`, after the change, so the function detects the gap by converting to UTC
  and back. When the result differs from the input, it uses the change instant `01:00Z`.

Both rules keep `scheduled_at` non-decreasing whenever local times are, and travel times guarantee they are. So
the order check of that TD-006 can never fail, and the function asserts it instead of reporting it to staff.
`expected_at` starts as `scheduled_at`, and `not_served` and `alternative_stop_id` start empty. FEAT-CORE-06 adds
the disruption step after this function in the planner (TD-003), not inside it, so the function stays pure and
unit-tested without a database.

- Rejected: computing in SQL (`AT TIME ZONE`). PostgreSQL maps a time in the gap forward by the offset, which
  breaks the gap rule, and the rules would live away from the unit tests.
- Rejected: one function per path. Generation, recompute and reinstatement would drift apart.

### TD-003: The trip planner: generate, reconcile, recompute

Serves: FR-NET-03, FR-NET-04, FR-NET-07.

`core/schedules/planner.py` holds `TripPlanner`, with no HTTP. It works on the request's connection through
`core/schedules/repository.py` and writes events through the outbox. Its operations:

- `generate(schedule, from_day, to_day)` creates the missing trips of a schedule's template trips on the days in
  the range that the schedule wins. Kept as a day range so that a rolling job can call it later (TD-010).
  `UNIQUE (schedule_trip_id, service_day)` makes it idempotent.
- `reconcile(line_id, days)` applies TD-005 to each day.
- `recompute_line(line_id)` recomputes the line's `scheduled` trips that have not started (TD-004). It is called
  by `NetworkService.update_line` when the stops or travel times changed, inside the line's `FOR UPDATE` lock.
  A rename recomputes nothing.

Recompute and reinstatement replace the trip's `trip_stop_times` rows: delete, then insert the new rows, because
the number of stops may change. They keep the `trips` row, with its `id`, `capacity`, `schedule_trip_id` and
`service_day`, and bump `updated_at`. A trip whose new stop times equal the stored ones is left alone and gets no
event.

`NetworkService` receives the planner as a protocol (`TripRecompute`) through its constructor, wired in
`core/network/api.py`, so `core/network/` does not import the schedule module's internals and its unit tests use
a fake.

- Rejected: recompute as a database trigger on `line_stops`. Hides a business rule in SQL, and a trigger cannot
  write snapshot events.
- Rejected: recompute after the line's transaction commits. A crash in between would leave trips that disagree
  with the line, and no event for them.
- Rejected: new trips for a line edit, withdrawing the old ones. Passengers' tickets and ticketing's copy refer to
  `trip_id`, which must stay stable.

### TD-004: "Started" is the first stop's expected time

Serves: FR-NET-07, NFR-DAT-03, FR-HIS-01.

A trip has started once its first stop's `expected_at <= now`, with `now` from the injected clock. Before that,
reconciliation may withdraw it, a line edit may recompute it, and staff may override its capacity. After that, it
is frozen (the ADDED rule in `platform-foundation`). `expected_at` is used rather than `scheduled_at`, so a trip
delayed at its first stop (FEAT-CORE-06) still counts as not started. Comparing UTC instants covers trips past
midnight and DST changes without special cases, like TD-003 of `add-network-management`.

For a trip that does not exist yet, or a withdrawn one, the planner computes the first stop's `scheduled_at` and
skips the run when it is at or before `now`. So publishing at `10:00` does not create today's `07:15` run, and
reconciliation never reinstates a run whose departure has passed. Days before today in Lisbon are never
generated: `from_day` is at least the Lisbon date of `now`. Any run of an earlier day departed before today's
midnight, so this rule covers past days too, and `from_day` only spares the planner a loop over them.

The proposal stated "never for days already past". This TD adds the departed runs of today. Without them, a base
trip that had already started would stay `scheduled` next to the override's trip generated for the same
departure, which had also passed: two buses on paper for one run that never happened.

- Rejected: "started" by `scheduled_at`. A delayed trip still waiting at its first stop would be frozen.
- Rejected: "started" by service day. A trip of yesterday running after midnight, or today's finished morning
  trips, would count as not started.

### TD-005: Reconciliation picks one winner per day

Serves: FR-NET-04, FR-NET-05, FR-NET-07.

For each day, the winner is the published schedule of the line with the highest `priority` whose window contains
the day and whose `days_of_week` contains its ISO weekday. The exclusion constraint guarantees at most one per
priority. Then, for trips of the line on that day that have not started (TD-004):

| Trip                                                      | Becomes                                                       | Event                  |
|-----------------------------------------------------------|---------------------------------------------------------------|------------------------|
| `scheduled`, of a schedule that is not the winner         | `withdrawn`                                                   | `core.trip.withdrawn`  |
| `withdrawn`, of the winner                                | `scheduled`, stop times recomputed (TD-003)                   | `core.trip.reinstated` |
| missing for a template trip of the winner                 | generated                                                     | `core.trip.scheduled`  |
| `cancelled`, or of the winner and already `scheduled`     | unchanged                                                     | none                   |

Cancelled trips stay as they are: a cancellation is a disruption's effect, and FEAT-CORE-06 reinstates them
through the same recompute. On a deactivated line, reconciliation withdraws but never generates or reinstates.
That happens only on withdrawal, because publishing requires an active line. `days` is the schedule's window from
`max(valid_from, today in Lisbon)` to `valid_to`. Publish and withdraw both call `reconcile`, so stacked
priorities (base, holiday, special event) resolve the same way whichever order staff publish and withdraw them
in.

- Rejected: separate publish and withdraw algorithms. Withdrawing a top override would have to know which lower
  schedule wins next, which is the same selection again.
- Rejected: deleting trips that lose a day. Ticketing and history refer to them (TD-004 of
  `add-core-schema-and-contracts`).

### TD-006: Schedule lifecycle and repeated requests

Serves: FR-NET-04, FR-NET-05, NFR-COM-06.

| Request    | `draft`                                             | `published`                     | `withdrawn`                     |
|------------|-----------------------------------------------------|---------------------------------|---------------------------------|
| publish    | checks, `published`, reconcile, events              | `200`, current state, no event  | `422 SCHEDULE_STATE_INVALID`    |
| withdraw   | `withdrawn` (discarded), no event, no trip          | `withdrawn`, reconcile, events  | `200`, current state, no event  |

Publish checks for a draft, in order (a published or withdrawn schedule is answered by the table first, so a retry
after a line deactivation still answers `200`):

1. the line is active (`422 LINE_NOT_ACTIVE`);
2. `valid_to` is not before today in Lisbon (`422 INVALID_SCHEDULE`);
3. the status change passes the exclusion constraint. Its violation (`23P01`) maps to `409 SCHEDULE_CONFLICT`.

A window that started in the past is accepted and generates from today.

A discarded draft keeps its row with status `withdrawn`: every lifecycle row is kept (TD-016 of
`add-core-schema-and-contracts`). No event is written, because no passenger ever saw the draft. `create` validates
the shape in the handler (`400`). It checks the window order and the 90-day limit (`422 INVALID_SCHEDULE`, also
backed by `schedules_window_check`) and that the line exists and is active. A past window is checked only at
publication, when it matters.

- Rejected: deleting a discarded draft. A second path that deletes rows, and `GET` on an id staff just used would
  answer `404`.
- Rejected: `422` on a repeated publish or withdrawal. A client retry after a timeout would look like a failure.
- Rejected: rejecting a past window at creation. A draft created in time could still go stale before it is
  published, so the check is needed at publication anyway.

### TD-007: Locks serialize publications, withdrawals and line edits per line

Serves: FR-NET-04, FR-NET-05, FR-OCC-01, NFR-REL-03.

| Operation                                   | Locks, in order                                                         |
|---------------------------------------------|-------------------------------------------------------------------------|
| publish, withdraw                           | line `FOR NO KEY UPDATE`, then check it is active (publish of a draft); schedule `FOR UPDATE`; the trips reconcile reads `FOR UPDATE OF trips` |
| update a line (FEAT-CORE-03, now with recompute) | line `FOR UPDATE`; new stops `FOR SHARE`; every trip of the line from today, whatever its status, `FOR UPDATE` |
| override a trip's capacity                  | trip `FOR UPDATE OF trips`                                              |

Each request reads `now` after its last lock.

The brief, and TD-007 of `add-network-management`, asked for `FOR SHARE` on the line when publishing. That
blocks a line deactivation, but two publications of the same line would both hold it at once. Each would then
reconcile without seeing the other's uncommitted status, and both schedules' trips could stay `scheduled` on a
shared day. `FOR NO KEY UPDATE` still blocks deactivation and line edits, which take `FOR UPDATE`, and makes
publications and withdrawals of one line wait for each other. It does not conflict with the `FOR KEY SHARE` that
foreign-key inserts take, so trip inserts and future disruption writes naming the line are not blocked. Lines are
independent.

Every path takes the line before any trip, and the capacity override takes only the trip, so no lock cycle is
possible. A stop cannot be deactivated while a publication generates trips at it: the stop is in the line's
sequence, so FEAT-CORE-03's rule answers `STOP_IN_USE` and no extra stop lock is needed.

Reconcile and recompute lock the trips they read. Without that lock, a recompute could read a trip of capacity
`80`, wait while a capacity override sets `100` and commits `core.trip.updated` with the old stop times, and then
write `core.trip.scheduled` with the new stop times and capacity `80`. Core's row would be right, but ticketing
would get two snapshots that are each partly stale. With the lock, the second request reads the row the first one
committed, so each event carries the committed row. Reading `now` after the trip locks makes the later commit
carry the later `updated_at` and `occurred_at`, so ticketing, which keeps the newest snapshot, ends on the row
core holds. A recompute therefore locks every trip of the line from today, then reads `now`, then picks those
not yet started.

- Rejected: `FOR SHARE` as in the brief. It allows the race above.
- Rejected: building the trip events from `UPDATE ... RETURNING` without the trip lock. The capacity would be
  right, but the recompute's `now` could predate the override's, and ticketing would drop the newer stop times as
  stale.
- Rejected: SERIALIZABLE. Every schedule endpoint would need a retry loop.
- Rejected: an advisory lock per line. It does the same as the row lock, but nothing else that locks the line
  would know about it.

### TD-008: Which event each change writes

Serves: FR-NET-06, NFR-REL-02, NFR-PRF-03.

The events follow the snapshot rule of TD-012 of `add-core-schema-and-contracts`. Each trip event's `occurred_at`
equals the trip's new `updated_at`, which is the request's `now`, shared by every row the request changes.

- **Publication and withdrawal**: one `core.schedule.published` or `core.schedule.withdrawn`, plus the trip
  events of TD-005.
- **Line edit**: one `core.line.updated` (FEAT-CORE-03), plus one `core.trip.scheduled` per recomputed trip.
  `core.trip.scheduled` goes only to ticketing (TD-013 of `add-core-schema-and-contracts`). So notification hears
  of the change once, through the line event, and FR-NOT-03 needs no de-duplication across a burst of trip
  updates. Ticketing receives a full new snapshot with the same `trip_id` and a newer `updated_at`, and replaces
  its copy.
- **Reinstatement**: one `core.trip.reinstated` carrying the recomputed snapshot. Notification needs it, because
  passengers subscribed to that trip are told it runs again. A second `core.trip.scheduled` for the recompute
  would repeat the same snapshot.
- **Capacity override**: `core.trip.updated`, which also reaches notification. That is one event for one
  deliberate change.

No-ops write nothing: repeated publish or withdraw, a discarded draft, the same capacity, and a recompute that
changes no stop time.

- Rejected: `core.trip.updated` for recomputed trips. Notification would receive one event per trip of the line,
  up to thousands for one edit, on top of `core.line.updated`.
- Rejected: no trip events for recompute. Ticketing's copy would keep stale stop times.

### TD-009: Capacity belongs to the trip and is overridden while not started

Serves: FR-OCC-01, NFR-SEC-01.

Generation copies `schedule_trips.capacity` to `trips.capacity`, and recompute and reinstatement keep the trip's
value. `PUT /api/v1/admin/trips/{trip_id}/capacity`:

1. locks the trip;
2. answers `422 TRIP_STATE_INVALID` unless the trip is `scheduled` and has not started (TD-004);
3. answers `200` with the current snapshot and no event when the capacity is unchanged;
4. otherwise writes the capacity, bumps `updated_at` and writes `core.trip.updated`.

The handler is in `core/trips/api.py`, because the resource is the trip; the rule is in `TripService`.

FR-OCC-01 is specified in `network-management`, not `occupancy`. Occupancy is ticketing's (FR-OCC-02 to
FR-OCC-07), but capacity is planned by core staff on the schedule. A core requirement in a ticketing-owned
capability would split ownership.

- Rejected: allowing overrides on started trips. Ticketing would compare a running trip's occupancy against a
  moving capacity, and the change would rewrite what the trip ran with (FR-HIS-01).
- Rejected: `409` for the state error. `409` is for duplicates and conflicts, and this is a business rule
  (`422`), like `SCHEDULE_STATE_INVALID`.

### TD-010: Generation stays at publication; the rolling job is a follow-up

Serves: FR-NET-03, NFR-PRF-03.

TD-003 of `add-core-schema-and-contracts` named the conditions for revisiting generation of the whole window at
publication. Two of them are now met:

- **Volume.** Trip volume per change has grown. A line edit now recomputes every unstarted trip in up to 90 days,
  each with a snapshot event to ticketing: about 5,400 events for a line with 60 trips a day.
- **A scheduler.** Core is getting a periodic loop: the outbox relay of FEAT-CORE-07.

A rolling job would keep only N days ahead generated, bounding both publication and recompute. It is deferred
because:

1. the loop does not exist yet, and building a second one now duplicates FEAT-CORE-07;
2. its tests need simulated days;
3. the final delivery is on 2026-12-11.

`generate(schedule, from_day, to_day)` takes a day range, so the job will be a second caller with no change to
the planner.

Follow-up, recorded as an issue linked to #51 and #54:

- a daily job keeping N days ahead, run by the FEAT-CORE-07 loop;
- an ADR, because it adds a scheduled process to core;
- `publish` and `recompute_line` limited to the same horizon.

- Rejected: building the job now. See the reasons above.
- Rejected: shortening the 90-day window instead. Staff would publish more often, and the volume of a line edit
  only shrinks in proportion.

### TD-011: Duplicate departures are a double run

Serves: FR-NET-03, FR-NET-05.

Two template trips of one schedule may depart at the same minute. Each has its own `schedule_trip_id`, capacity
and trips, so a reinforcement bus at a peak is expressed directly. This is valid data, as with non-adjacent
repeated stops (TD-004 of `add-network-management`). Warning staff before saving is a client concern for
FEAT-WEB-06 (#61).

- Rejected: rejecting duplicates. It rules out reinforcement runs.
- Rejected: one template trip with a doubled capacity. Ticketing would count one trip, not two buses.

### TD-012: Contract changes coordinated in this change

Serves: NFR-COM-03, NFR-COM-08.

In `core-v1.yaml`:

- `ScheduleInput.trips[]` becomes `{departure, capacity}`. `departure` is a component `DepartureTime`,
  `"HH:MM"` from `00:00` to `23:59`. Both fields are required, with `additionalProperties: false`.
- `TemplateTrip` is `{schedule_trip_id, departure, capacity, stop_times}`. Each `TemplateStopTime` gains a
  required `stop_id`, because `ScheduleDetail.stops` is removed. The trips of `Timetable` use the same schema.
- `createSchedule` and `publishSchedule` gain `422 LINE_NOT_ACTIVE`.
- `overrideTripCapacity` gains `422 TripStateInvalid`.
- The six operations' descriptions follow TD-005 and TD-006 and lose the TD-005 copy sentence of
  `add-core-schema-and-contracts`. They get `x-implemented: true`.

The Schedule summary drops `outdated`. No client sends schedules or reads these shapes yet, so the HTTP side is
coordinated here, as FEAT-CORE-03 did for lines, and the path stays `/api/v1`. The notification, ticketing and web
owners are named in the PR.

For events, removing a required field is a breaking change (`contracts/README.md`, Versioning). The event
compatibility gate of #102 compares every event schema and the data schemas it references with the pull request
base, and refuses such a change under an unchanged `event_version`. So the schedule events move to version 2, as
the network events did (TD-013 of `add-network-management`):

- `schemas/schedule-summary-v1.schema.json` and the v1 event schemas of `core.schedule.published` and
  `core.schedule.withdrawn` stay exactly as they are on `main`.
- New `schemas/schedule-summary-v2.schema.json` without `outdated` carries the summary core produces, and the
  schedule responses of `core-v1.yaml` reference it. Narrowing a response is compatible for HTTP clients.
- New `events/core.schedule.{published,withdrawn}-v2.schema.json` reference it, with the `x-consumers` and
  `x-queues` of v1 and one example each.
- Core writes both schedule events with `event_version` 2. The v1 schemas stay until notification has moved;
  core never writes a v1 schedule event.
- Notification lists the versions it handles per event type, so it must accept the v2 schedule events before
  core's outbox relay (FEAT-CORE-07) publishes them. That is a coordinated follow-up with the notification owner.

- Rejected: keeping `outdated` in v1, always `false`. Passes the gate without consumer work, but the field would
  carry no information (decided with the core owner on 2026-12-08, after the gate reached this branch).
- Rejected: keeping v1 with a recorded exception for events never published. As in TD-013 of
  `add-network-management`, an exception weakens the gate for every later change.

### Interactions across components

| Interaction | Mode, and why | Contract | Timeout / retries | Dependency down | Duplicates | Consistency |
|-------------|---------------|----------|-------------------|-----------------|------------|-------------|
| core -> broker -> ticketing: trip events | async: ticketing must keep validating while core is busy or down (NFR-COM-04) | `contracts/events/core.trip.*` | relay retries from the outbox (FEAT-CORE-07) | broker down: events wait in the outbox; staff requests succeed | ticketing dedupes on `event_id` and keeps the newest `updated_at` per `trip_id` | outbox rows in the change's transaction (invariant 6) |
| core -> broker -> notification: schedule, line and trip change events | async: notification must not slow down staff edits | `contracts/events/core.schedule.*`, `core.line.updated`, `core.trip.withdrawn`, `.reinstated`, `.updated` | as above | as above | dedupe on `event_id`; one `core.line.updated` per line edit (TD-008) | as above |
| web -> core: admin schedule and capacity endpoints | sync: staff need the result to continue | `contracts/openapi/core-v1.yaml` | client side, per web's shell | core database down: `503 DEPENDENCY_UNAVAILABLE` | publish, withdraw and capacity are idempotent (TD-006, TD-009); create is not retried by the client | single database transaction |

### Data

Owned by core.

- **Migration `009_schedule_departures.sql`** adds `schedule_trips.departure_minutes` with its check, named
  `schedule_trips_departure_minutes_check`. Its comment records the revised `scheduled_at` rule, because `006`'s
  comment cannot be edited.
- **Compatibility.** The previous release, FEAT-CORE-03, never writes or reads `schedule_trips`, so the table is
  empty in every deployed database and `NOT NULL` needs no default or backfill.
- **Lifecycle and retention** are unchanged from TD-016 of `add-core-schema-and-contracts`:
  - schedules are `draft`, `published` or `withdrawn` and kept, discarded drafts included;
  - template trips are kept;
  - trips are `scheduled`, `cancelled` or `withdrawn` and kept;
  - `trip_stop_times` is replaced only before the trip starts and frozen after.

  The `outdated` flag drops out of that lifecycle.
- **Retired tables.** `schedule_stops` and `schedule_trip_stop_times` stay empty and unused until a later release
  drops them, with `schedules.outdated`.

## Risks / Trade-offs

- [A publication or line edit writes thousands of trips and events in one transaction, holding the line lock for
  seconds] → Only staff requests on the same line wait. Ticketing reads its own copy. Consultation (FEAT-CORE-05)
  takes no lock. The rolling job (TD-010) bounds the volume later. The integration tests measure a 90-day
  publication for the README.
- [The gap rule depends on detecting non-existent local times in `zoneinfo`] → Unit tests cover both Lisbon
  transitions (2026-10-25, 2027-03-28) and a trip spanning midnight on each.
- [Ticketing assumed `core.trip.scheduled` arrives once per `trip_id`] → The snapshot rule already makes it
  replace its copy when `updated_at` is newer. Its owner is told in the PR. A contract test checks a second
  `core.trip.scheduled` example with the same `trip_id`.
- [`FOR NO KEY UPDATE` differs from the `FOR SHARE` in the brief and in TD-007 of `add-network-management`] →
  Stronger, so FEAT-CORE-03's guarantee still holds. The reason is recorded in TD-007, and a race test covers two
  concurrent publications.
- [Removing `outdated` from the Schedule summary is a breaking event change] → The schedule events move to
  `event_version` 2 with `schedule-summary-v2`, and v1 stays unchanged (TD-012). Notification accepts the v2
  schedule events before core's outbox relay (FEAT-CORE-07) publishes them.
- [The rule that `scheduled_at` never changes was relied on elsewhere] → Every reader so far compares instants
  for trips still to run, and those are recomputed together with their stop times, in one transaction.

## Migration Plan

1. Update `core-v1.yaml`, add `schedule-summary-v2.schema.json` and the v2 schedule event schemas (TD-012), and
   update the contract tests.
2. Add `009_schedule_departures.sql` and its rollback. Prove both on an empty database and on one migrated to
   `008` with network data, and prove that the rollback refuses while a template trip exists. Update
   `testsupport/core_seed.py`.
3. Deploy core; the migrate step applies `009` before core starts.

Rollback: redeploy the previous core image and keep `009` applied. The previous release never reads
`schedule_trips` and ignores trips beyond what FEAT-CORE-03's in-use checks read, so it runs unchanged on the new
schema and data. `009`'s rollback drops the check and the column. It refuses, and changes nothing, while
`schedule_trips` holds rows, because the departures could not be recovered and re-applying `009` would fail on
`NOT NULL`. Trips already generated stay valid under the previous release.
