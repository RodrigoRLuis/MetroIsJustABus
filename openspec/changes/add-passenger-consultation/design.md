# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- The seven reads are fully specified in `contracts/openapi/core-v1.yaml` (FEAT-CORE-05, `x-implemented:
  false`), and the web already calls them (`web/src/api/coreNetwork.ts`). Their shapes are fixed.
- `add-core-schema-and-contracts` (archived) decided:
  - TD-004: the published schedule with the highest priority wins a day;
  - TD-007: the timetable answers "what is planned" and departures answer "what is running";
  - TD-008: disruptions keep the scope the operator declared, in `disruption_lines`, `disruption_stops` and
    `disruption_trips`. Their status is derived, not stored.
- `add-schedules-and-trips` (PR #98, the base of this branch):
  - TD-001: a template trip is a departure;
  - TD-002: `core/trips/timing.py` `stop_times()` computes stop times from the line's current travel times with
    Lisbon's DST rules, and `lisbon_instant()` maps a service day's local time to UTC;
  - `LineDays.winner` in `core/schedules/planner.py` picks the day's schedule;
  - `detail()` in `core/schedules/service.py` renders template trips with computed stop times.
- Migration `007` created the disruption tables, and `006` the trip columns `expected_at`, `not_served` and
  `alternative_stop_id`. Nothing writes them yet; FEAT-CORE-06 will. This change only reads them, and tests seed
  them through `testsupport/core_seed.py`.
- Existing indexes: `trip_stop_times (stop_id, expected_at)`, `trips (line_id, service_day)`,
  `line_stops (stop_id)`, and one on the non-key column of each disruption join table.
- `core/database.py` sets a 150 ms statement timeout and a 2 s connect timeout. Failures surface as `503
  DEPENDENCY_UNAVAILABLE`. The web calls consultation reads with a 200 ms timeout and one retry.
- `core/network/repository.py` `stop_in_use` already treats a disruption as open while it is neither resolved nor
  withdrawn and its `ends_at` is null or in the future.
- The trip reads `listTrips` and `getTrip` (FEAT-CORE-01) are public already. They are the "trips of a line on a
  date" half of FR-INF-05, and this change does not touch them.

## Goals / Non-Goals

**Goals:**

- Each read is one handler -> service -> repository path in the module that owns its data, with no copied
  query or rule.
- Disruption matching is one definition, used by the list and by the timetable notices. CORE-06 extends it
  instead of replacing it.
- Every read stays inside the statement timeout at nominal volume. The evidence is reproducible: a CI test of
  query plans, and an on-demand load measurement.

**Non-Goals:**

- Caching or materialized views. The indexes are enough at nominal volume (TD-009). A cache would add
  invalidation for data that CORE-06 changes.
- Pagination of lines, stops and disruptions. The contract has none, and the network is small.
- Any write path or event.

## Decisions

### TD-001: Each read lives in the module that owns its data

Serves: FR-INF-01 to FR-INF-08.

Each read follows handler -> service -> repository in the module that owns the data:

| Module | Reads |
|---|---|
| `core/network/` | `listLines`, `getLine`, `listStops`, `getStop` |
| `core/schedules/` | `getLineTimetable` |
| `core/trips/` | `listStopDepartures` |
| new `core/disruptions/` | `listDisruptions`, plus the timetable notice query and the derived status |

- The public handlers sit next to the staff handlers in the same blueprints. They have no `require_auth`, so an
  `Authorization` header is never read (FR-INF-09).
- `core/disruptions/` registers its own blueprint in `core/app.py`. CORE-06 later adds the staff write side
  there.
- Cross-module use goes through the services' `Protocol` stores, as the planner already does with
  `core.trips`:
  - the timetable service asks a disruption reader for its notices;
  - the departures service asks the network repository whether the stop exists and is active, through a new
    `find_stop`, which `getStop` also uses.
- The query-parameter parsers (`parse_uuid`, `parse_date`, `parse_instant`) are reused from `core/trips/api.py`
  and `core/network/api.py`.

Rejected:

- A single `core/consultation/` module. It would duplicate the network, schedule and trip queries those modules
  already hold. It would also leave CORE-06's disruption write side without a home, or split disruptions across
  two modules.

### TD-002: Deactivated lines and stops are readable by id, never listed

Serves: FR-INF-01, FR-INF-02, FR-INF-03.

- `getLine` and `getStop` answer `200` with `status: deactivated` for a deactivated item.
- The timetable of a deactivated line is empty: `schedule_id` `null`, no trips, no notices. So are the
  departures of a deactivated stop. Nothing runs there, and these are passenger-facing "what to expect" views.
- `StopDetail.line_ids` lists active lines only, as its schema says. A deactivated stop therefore has none,
  because an active line never holds a deactivated stop (FEAT-CORE-03).
- `listLines` and `listStops` list active items only.
- An unknown id answers `404`.

Rejected:

- `404` for deactivated items. Past trips, tickets and notifications link to these ids, and a `404` would claim
  the line or stop never existed. The web's "Stop no longer in service" text relies on telling the two apart.
- A `status` filter on the public lists, as the staff lists have. The contract does not define one, and
  passengers have no use for deactivated items in a list.

### TD-003: The timetable reuses the winner rule and the template rendering

Serves: FR-INF-04, FR-INF-05, NFR-DAT-03.

- The winner rule moves to `winning_schedule(schedules, day)` in `core/schedules/model.py`. `LineDays.winner`
  delegates to it, so reconciliation and the timetable cannot disagree on which schedule applies (TD-004 of
  `add-core-schema-and-contracts`).
- The template-trip rendering in `detail()` moves to `template_trips(schedule, line_stops, day)`, used by
  `detail()` and by the timetable. It calls `stop_times()` for the requested date.
- Local times are wall-clock minutes after the service day's midnight. So a DST date shows the same local times
  as any other date, and times past midnight show as `24:35`. `stop_times()` already orders stop times on both
  transitions, and only its instants depend on the date, which the timetable does not return.
- The service reads three things through the schedule repository: the line's status, its stops, and its
  published schedules covering the date (the existing `published_schedules(line_id, date, date)`). Then it asks
  the disruption reader for the notices (TD-004).
- Trips are ordered by departure, the repository's existing order.

Rejected:

- Building a `LineDays` with no trips just to call `winner`. It couples the read to the planner's data shape.
- Deriving the timetable from generated trips. TD-007 of `add-core-schema-and-contracts` already rejected it:
  dates beyond generation would show nothing.

### TD-004: Timetable notices match the line and the Lisbon day, or a trip of that service day

Serves: FR-INF-07, NFR-DAT-03.

For line L and date D, a disruption is a notice when all of these hold:

1. `disruption_lines` contains L.
2. It is not withdrawn.
3. Its effective window is not empty. The window runs from `starts_at` to `LEAST(ends_at, resolved_at)`, where
   PostgreSQL's `LEAST` ignores nulls, and is open-ended when both are null. A disruption resolved before it
   started never took effect.
4. Either the window overlaps the Lisbon calendar day `[lisbon_instant(D, 0), lisbon_instant(D + 1, 0))`, or
   one of its `disruption_trips` is a trip with `line_id = L` and `service_day = D`.

Notices are ordered by `starts_at` and then `disruption_id`, and each carries its derived status (TD-005).

- The day bounds come from `lisbon_instant` in `core/trips/timing.py`. So the day lasts 25 hours on 2026-10-25
  and 23 hours on 2027-03-28. Local midnight always exists in Lisbon, because the transitions happen at 01:00
  UTC.
- Resolved disruptions stay notices over their effective window. The timetable describes a whole date, which
  can be in the past, and the web already hides resolved and withdrawn notices on its own (its "Schedule shows
  its disruption notices" scenario).
- The trip clause catches trips of service day D that run past midnight. It goes through the
  `disruption_trips (trip_id)` index and the trips primary key.

Rejected:

- Matching the calendar day only. It misses a cancellation of D's `24:35` trip that falls on D + 1.
- Matching a 48-hour span from D's midnight. It pulls the next day's disruptions into D's timetable.
- Excluding resolved disruptions. A timetable for a past date would then hide what happened.

### TD-005: Disruption status is derived in one function

Serves: FR-INF-07, FR-INF-08.

Status is derived in order, by a pure function in `core/disruptions/service.py` over the row and the injected
clock's `now`:

1. `withdrawn` if `withdrawn_at` is set;
2. `resolved` if `resolved_at` is set, or `ends_at` is set and at or before now;
3. `planned` if `starts_at` is after now;
4. `active` otherwise.

- "Active and planned" in the list is the SQL predicate `withdrawn_at IS NULL AND resolved_at IS NULL AND
  (ends_at IS NULL OR ends_at > now)`. This is the open predicate `stop_in_use` already uses. It is defined once
  in the disruption repository.
- The Disruption schema defines `active` as inside the window and `resolved` as set by staff. It says nothing
  of a window that ended without a staff action. This design treats that disruption as `resolved`:
  - The enum has no `ended` value, and adding one would change the contract shape.
  - Showing it as `active` would tell passengers a finished disruption still applies.
  - It matches the open predicate of FEAT-CORE-03.

  CORE-06 owns the write side and can revisit this. A unit test pins the rule.
- The response body is the `disruption-v1` schema. Its `line_ids`, `stop_ids` and `trip_ids` are aggregated
  from the join tables, sorted for stable output.

Rejected:

- Deriving status in SQL in each query. The list and the notices would each carry a copy of it.
- Storing status. TD-008 of `add-core-schema-and-contracts` chose derivation, so that no scheduler is needed.

### TD-006: The stop filter reaches line-wide disruptions, not other stops' diversions

Serves: FR-INF-08, FR-INF-07.

- `line_id=L` keeps disruptions whose `disruption_lines` contains L.
- `stop_id=X` keeps disruptions whose `disruption_stops` contains X. It also keeps those that have no
  `disruption_stops` row and whose `disruption_lines` contains an active line whose `line_stops` contains X.
- Both filters together must both match.
- An unknown but well-formed id answers `200` with no items. The contract declares no `404` here, and a filter
  that matches nothing is not an error.

So a line-wide cancellation reaches every stop of its line, and a diversion reaches only the stops it names.
Every filter is an `EXISTS` over an indexed join table: `disruption_lines (line_id)`, `disruption_stops
(stop_id)` and `line_stops (stop_id)`.

Rejected:

- Matching any disruption of a line serving X. Every diversion would flag every stop of the line, and the web
  would badge stops that are served normally.
- Matching `stop_ids` only. Line-wide cancellations would be invisible at stops.

### TD-007: Departures read the stop's index and skip each trip's last stop

Serves: FR-INF-06, FR-INF-07, NFR-DAT-03, NFR-PRF-01.

The departures query:

- starts from the stop times with `stop_id = X` and `expected_at >= from`, through the
  `trip_stop_times (stop_id, expected_at)` index;
- joins trips whose status is `scheduled` or `cancelled`;
- keeps a stop time only when another stop time of its trip has a higher sequence. That `EXISTS` probes the
  primary key `(trip_id, sequence)`;
- orders by `expected_at` and then `trip_id`, and stops at `LIMIT`.

The handler validates the query values:

- `from` defaults to the injected clock's now. It must be an instant with a time zone (`parse_instant`).
- `limit` defaults to 10 and must be an integer from 1 to 50.
- An unknown stop answers `404`, and a deactivated stop gets empty items (TD-002).

What each departure shows:

- Withdrawn trips are left out: the Departure status enum has only `scheduled` and `cancelled`, and a withdrawn
  trip was never going to run.
- Cancelled trips are listed. Passengers waiting at the stop need to see the cancellation (FR-INF-07).
- `not_served` and `alternative_stop_id` are returned as stored.
- `local_time` is the stored `local_minutes`, so a trip past midnight reads `24:35`.
- Ordering and filtering compare stored UTC instants. That handles DST without time-zone arithmetic (TD-006 of
  `add-core-schema-and-contracts`).

Rejected:

- Filtering on `scheduled_at`. A delayed trip would vanish once its scheduled time passed, though the bus has
  not come yet.
- Including the last stop. Nobody departs from the end of the line, and the web would list arrivals as
  departures.
- Excluding trips of deactivated lines. The line guard of FEAT-CORE-03 already leaves no scheduled trip still to
  run on a deactivated line, so the extra join would buy nothing.

### TD-008: Diverted trips are not listed at their alternative stop

Serves: FR-INF-06, FR-INF-07 (scope boundary).

A diversion stores `not_served` and `alternative_stop_id` on the affected stop time, but no time at the
alternative stop. Listing the trip there would need an invented time. So the trip appears only at its own stop,
marked not served, with the alternative named. The web already shows it that way.

Follow-ups:

- CORE-06 (#53): staff enter two travel times, to and from the alternative stop. Core computes an expected time
  there and shifts the later stops. Departures at the alternative stop then become possible. This is posted as a
  comment on #53.
- TKT-05 (#37): validating a ticket at the alternative stop answers `STOP_OUTSIDE_TRIP` today. This is raised on
  #37.

Rejected:

- Listing the trip at the alternative stop with the original stop's time. That time is wrong by the length of
  the detour, and passengers would plan by it.

### TD-009: Performance evidence: plan checks in CI, a load measurement on demand

Serves: NFR-PRF-01, NFR-PRF-05.

**A. Plan checks in CI.** An integration test module seeds the nominal volume once (module-scoped database),
runs `ANALYZE`, and `EXPLAIN (FORMAT JSON)`s each read's SQL with representative parameters:

- departures, by stop and limit;
- timetable notices, with the trip clause;
- the disruption list, with a stop filter.

It fails if any plan contains a `Seq Scan` on `trips` or `trip_stop_times`. The repositories expose these
statements as module constants, so the test explains the exact SQL the endpoints run. This gates CI without
depending on runner speed.

**B. Load measurement on demand.** `make test-performance` runs:

1. it seeds the local compose database (TD-010);
2. it runs `tests/performance/consultation_load.py` against `http://localhost:8000`.

The script uses only the standard library (`urllib.request`, `concurrent.futures.ThreadPoolExecutor`,
`statistics`):

- 10 workers spread requests evenly over the seven reads, with ids taken from `listLines` and `getLine`;
- after a warm-up, it records each request's time and status;
- it prints the count, median and p95 per read;
- it exits non-zero if any p95 is above 200 ms or any request does not answer `200`.

200 ms is the web's per-attempt consultation timeout from the project timeout table. It is stricter than the
500 ms of NFR-PRF-01, so a pass covers the requirement with margin for the retry. The results are recorded in
`review.md`. They are not a CI gate, because shared runners make timing unreliable.

Rejected:

- k6 or locust. Either is a new technology, which needs an ADR, and needs a container or package in the
  pipeline, for a measurement a 100-line script can make.
- Deferring the measurement. FEAT-CORE-05 is the feature that names NFR-PRF-01, and the web's 200 ms timeout
  depends on it.
- Timing assertions inside the integration tests. They would be flaky on CI runners and would not run under
  concurrent load.

### TD-010: One generator defines the nominal volume

Serves: NFR-PRF-01, NFR-PRF-05.

`testsupport/consultation_volume.py` emits one SQL script, set-based with `generate_series`, for a start date.
The script creates:

- 20 active lines of 25 stops each, over 400 stops, so interchange stops are served by several lines;
- per line, one published schedule of 90 days, every day, with 55 departures from 05:00 every 20 minutes;
- the trips of those 90 days, about 99k, with their about 2.5M stop times;
- 40 disruptions across lines, stops and trips, mixing planned, active, resolved and withdrawn.

It writes through the owner role and bypasses the planner, because what it sets up is volume, not behaviour:

- Stop instants are computed with PostgreSQL's `AT TIME ZONE 'Europe/Lisbon'`. That can differ from TD-006's
  gap rule for one hour a year, which does not matter for timing.
- Correctness tests keep using `core_seed.py` and the planner.

The generator is used in two places:

- the plan-check test executes the script through psycopg;
- `make test-performance` pipes `python -m testsupport.consultation_volume --start "$(date +%F)"` into
  `docker compose exec -T core-db psql -U core -d core_db -v ON_ERROR_STOP=1`.

The compose database is not published on the host, so `psql` runs inside its container. The script refuses to
run when lines already exist, so a second run cannot double the volume. `docker compose down -v` resets the
database.

Rejected:

- Seeding through the staff API. Publishing 90 days of 55 trips on 20 lines creates 2.5M stop times through the
  planner, and that takes minutes, which is not what is being measured.
- A separate generator for CI and for the load test. "Nominal" would drift between them.

### TD-011: Contract: implemented flags and descriptions only

Serves: FR-INF-01 to FR-INF-09.

The seven FEAT-CORE-05 operations get `x-implemented: true`. Their descriptions gain the rules clients rely on:

- `getLine` and `getStop`: deactivated items readable by id (TD-002);
- `listLines` and `listStops`: active only;
- `listStops`: the literal, case-insensitive `name` match;
- `getLineTimetable`: the notice rule (TD-004);
- `listStopDepartures`: scheduled and cancelled trips, last stop excluded (TD-007);
- `listDisruptions`: the line and stop filters and the derived status (TD-005, TD-006).

No schema, response or error code changes, so the web needs no change and no version bump is involved
(invariant 12). The contract tests check the flags, the `x-feature`, the absence of `security`, and the
declared error codes of each operation, as they do for FEAT-CORE-04.

Rejected:

- A `status` field on Timetable or DepartureList for deactivated items. It would change the contract shape, and
  `getLine` and `getStop` already carry the status.

### Interactions across components

| Interaction | Mode | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| web -> core, the seven reads | synchronous REST: a passenger waits for the answer (NFR-COM-04) | `contracts/openapi/core-v1.yaml` | web: 200 ms per attempt, one retry after 50 ms; core: 150 ms statement timeout, 2 s connect timeout | core answers `503 DEPENDENCY_UNAVAILABLE` with the `correlation_id`. The web shows its unavailable state per section (NFR-AVL-03, existing web spec) | reads are safe and idempotent, so a retried read changes nothing (NFR-COM-06) | single component, read-only: each read is one transaction on core's database, so it sees one committed state (NFR-COM-07 not involved) |

No new path is added. Ticketing and notification are unaffected.

### Data

- No new data and no migration. Owner: core.
- The reads use tables of `004`, `006`, `007` and `008` and their existing indexes.
- Lifecycle and retention are unchanged (TD-016 of `add-core-schema-and-contracts`).
- The nominal-volume data exists only in throwaway test databases and in a developer's local compose volume. It
  is never seeded into a deployed environment: the make target talks to the local compose project only.

## Risks / Trade-offs

- [Seeding 2.5M stop times makes the integration suite slower, by about 20-40 s] → Seeding is set-based and
  happens once per module. If CI time becomes a problem, the test may cut the days, but only while the plans
  still choose the indexes, and the cut is noted in `review.md`.
- [The planner's choice depends on statistics, so a plan could flip on different data] → The test runs
  `ANALYZE` on the nominal data, which is the volume NFR-PRF-01 names. A flip is a real regression worth
  failing on.
- [The load measurement is on demand, so a regression in timing could merge unnoticed] → The plan checks gate
  CI on the cause that matters most (full scans of the large tables). The load run is part of the review
  evidence for this change, and the README says when to rerun it.
- [Deriving `resolved` for a window that ended without staff action is a design reading, not a stated
  requirement] → It is recorded here and pinned by a unit test. CORE-06 owns the write side and can change it in
  one function.
- [The stop filter's line-wide rule reads `line_stops` of active lines. A disruption of a since-deactivated line
  then no longer reaches its old stops] → Intended: a deactivated line runs no trips, so its disruptions no
  longer affect anyone at those stops. Filtering by `line_id` still finds them.
- [Base branches are still open (#93, #98)] → This branch is stacked on `feat/add-schedules-and-trips` and has
  `main` merged in for the `passenger-information` spec of #99. It is rebased when #93 and #98 merge.

## Migration Plan

1. Update `core-v1.yaml` (flags and descriptions) and the contract tests.
2. Deploy core. There is no migration step, and the new routes are live on start.
3. Verify with `GET /version` and a smoke read of `GET /api/v1/lines` on the deployed system.

Rollback: redeploy the previous core image. No data or schema changed. The web then gets `404` from the missing
routes and shows its unavailable or not-found states, as it does today.

## Open Questions

None. The follow-ups are in TD-008 and the proposal: alternative-stop timing (CORE-06, #53), alternative-stop
validation (TKT-05, #37), and labelling timetable rows by `stop_id` (web).
