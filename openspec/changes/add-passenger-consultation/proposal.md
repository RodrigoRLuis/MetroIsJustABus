# Proposal

## Why

Passengers still cannot consult the network. The web screens for lines, stops, schedules, departures and
disruptions are merged (PR #87, `add-web-network-consultation`). The seven core reads they call are specified in
`contracts/openapi/core-v1.yaml` under FEAT-CORE-05, but core does not implement them yet. Staff can now build
the network (FEAT-CORE-03) and publish schedules that generate trips (FEAT-CORE-04), so these reads have data to
serve. This change (FEAT-CORE-05, issue #52) implements them in core, publicly and read-only. It also produces
the first evidence for the consultation performance target.

Requirements: FR-INF-01 (Must), FR-INF-02 (Must), FR-INF-03 (Must), FR-INF-04 (Must), FR-INF-05 (Must),
FR-INF-06 (Should), FR-INF-07 (Must), FR-INF-08 (Must), FR-INF-09 (Should), NFR-PRF-01 (Should),
NFR-PRF-05 (Should), NFR-DAT-03 (Must)

## What Changes

- **Seven public reads in core.** None needs a token, and an `Authorization` header is ignored:
  - `listLines`: active lines by code;
  - `getLine`: a line with its ordered stops;
  - `listStops`: active stops by name, with a case-insensitive name search;
  - `getStop`: a stop and the active lines serving it;
  - `getLineTimetable`: the planned timetable of a line for a date;
  - `listStopDepartures`: the next departures at a stop across all lines;
  - `listDisruptions`: active and planned disruptions, filtered by line, by stop or by both.
- **Deactivated lines and stops stay readable.** `getLine` and `getStop` answer `200` with `status: deactivated`,
  because past trips, tickets and notifications still link to them. Their timetable and departures are empty,
  and the public lists show active items only. An unknown id answers `404` (`LINE_NOT_FOUND`,
  `STOP_NOT_FOUND`), and a malformed id or query `400 VALIDATION_ERROR`.
- **Timetable = what is planned** (TD-007 of `add-core-schema-and-contracts`):
  - The template trips come from the published schedule that wins the date by priority (TD-004 there). Their
    local stop times are computed from the line's current travel times, with the stop-time function of
    `add-schedules-and-trips`.
  - When no published schedule covers the date, `schedule_id` is `null` and `trips` is empty.
  - `notices` holds the disruptions of the line that touch the date. This includes trips of that service day
    that run past midnight, and resolved disruptions over their effective window. Withdrawn disruptions are
    never notices.
- **Departures = what is running:**
  - stop times at the stop, from `from` (default: now), ordered by `expected_at` and then `trip_id`;
  - scheduled and cancelled trips; withdrawn trips are left out;
  - a trip's last stop is never a departure;
  - `not_served` and `alternative_stop_id` as stored;
  - `limit` defaults to 10, at most 50.
- **Disruption filters.** `line_id` matches disruptions whose lines contain it. `stop_id` matches disruptions
  that name the stop, or that name no stops and cover an active line serving it. So a line-wide cancellation
  reaches every stop of its line, and a diversion reaches only the stops it names. Status is derived from the
  window and the staff-set instants, as the Disruption schema states.
- **New `core/disruptions/` module**, read side only. FEAT-CORE-06 adds the write side there.
- **Performance evidence** for NFR-PRF-01:
  - integration tests that seed a nominal volume and assert that each read's query plan uses its index, in CI;
  - `make test-performance`, an on-demand load script with the standard library only against the compose
    stack. It reports the p95 of each read and fails above 200 ms, the web's per-attempt consultation timeout.
  - One seed generator defines "nominal" for both: about 20 lines of 25 stops, a 90-day schedule (about 100k
    trips) and 10 concurrent clients.
- **Contract:** no change of shape. The seven operations get `x-implemented: true`, and their descriptions state
  the rules above where clients depend on them (filters, deactivated items, notices).
- **Out of scope:**
  - registering, updating, resolving and withdrawing disruptions, and applying their effects to trips
    (FEAT-CORE-06);
  - listing diverted trips at their alternative stop. No time exists there until FEAT-CORE-06 computes one
    (follow-up on #53);
  - checking a ticket at an alternative stop (TKT-05, raised on #37 as `STOP_OUTSIDE_TRIP`);
  - web changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `passenger-information`: adds core-side requirements ("Core SHALL ...") next to the web's existing ones:
  - consultation of lines and stops without an account;
  - the planned timetable and its disruption notices;
  - next departures at a stop;
  - disruptions filtered by line or stop;
  - the consultation response time with its verification.

  The capability was created by `add-web-network-consultation` and archived to `openspec/specs/` by PR #99.
  None of the web's requirements change.

## Impact

- **core** (owns `passenger-information` on the server side; FR-INF belongs to core):
  - `core/network/`: public handlers, service and repository reads for `listLines`, `getLine`, `listStops` and
    `getStop`;
  - `core/schedules/`: `getLineTimetable`. It reuses the winner rule of `planner.py` and the template-trip
    rendering of `service.py`, both factored out so that they are shared, not copied;
  - `core/trips/`: `listStopDepartures`;
  - new `core/disruptions/` (handler, service, repository): `listDisruptions`, the derived status and the
    timetable notice query;
  - `core/app.py` registers the new blueprint.
- **Migration:** none. The tables of `004`, `006` and `007` and their indexes serve every read:
  `trip_stop_times (stop_id, expected_at)`, `trips (line_id, service_day)` and the disruption join-table
  indexes. Disruption tables are read only.
- **contracts/** `openapi/core-v1.yaml`: `x-implemented: true` and description text on the seven FEAT-CORE-05
  operations. No schema changes, no new error codes, no event changes.
- **Events:** none written or consumed.
- **web:** no code change. It already consumes these reads. Follow-up: it can label timetable rows by the
  `stop_id` that `TemplateStopTime` now carries.
- **ticketing, notification:** unaffected.
- **testsupport/:**
  - `core_seed.py` gains a disruption helper and trip stop options (`expected_at`, `not_served`,
    `alternative_stop_id`), because tests seed disruptions directly until FEAT-CORE-06;
  - a new nominal-volume generator, shared by the index tests and the load script.
- **Tests:**
  - unit tests for the derived status, notice windows (DST days) and query-parameter validation;
  - integration tests against PostgreSQL for every read, its `404`, `400` and `503` cases, the disruption
    matching rules, the DST and past-midnight cases, and the index use at nominal volume;
  - contract tests of every response against `core-v1.yaml`;
  - the on-demand load test `make test-performance`.
- **Documents:** a README section on passenger consultation and on running `make test-performance`. No ADR: the
  load script uses only the standard library, so it adds no technology.
- **Deployment configuration:** none. The `Makefile` gains `test-performance`, which seeds the local compose
  database and is never run against a deployed environment.
- **Follow-ups:**
  - CORE-06: alternative-stop timing, then departures at the alternative stop (#53);
  - TKT-05: validation at the alternative stop (#37);
  - web: labelling timetable rows by `stop_id`.
