# Proposal

## Why

Core's tables for stops, lines and their stop sequence exist since `004_network.sql`, and the six staff operations
on them are specified in `core-v1.yaml`, but none is implemented: staff cannot build the network, so schedules
(FEAT-CORE-04), passenger consultation (FEAT-CORE-05), disruptions (FEAT-CORE-06) and the staff screens
(FEAT-WEB-06, #61) have no data to work with. This change (FEAT-CORE-03, issue #50) implements network management
now that the staff role check exists (FEAT-CORE-02), and fixes the consistency rules the contract left open:
when a line may be deactivated, what keeps a stop "in use", repeated stops in a sequence, case of line codes, and
concurrent edits.

Lines also gain the travel time from the first stop to each stop. The exploration for FEAT-CORE-04 (#51) decided
that schedules will hold only departure times and that a trip's stop times are its departure plus the line's
travel times, so that a line change flows into schedules: a schedule with a time at every stop cannot absorb a new
stop. The travel times belong to the line, so this change, which builds lines, adds them.

Schedule planning happens outside the system and is its source of truth: core records the network staff enter and
rejects inconsistent data, but never creates or withdraws schedules by itself.

Requirements: FR-NET-01 (Must), FR-NET-02 (Must), FR-NET-05 (Should), FR-NET-06 (Must), FR-NET-07 (Should),
NFR-SEC-01 (Must), NFR-REL-02 (Must)

## What Changes

- Implement staff creation, update and deactivation of stops (`/api/v1/admin/stops`) and lines with their ordered
  stop sequence and the travel time to each stop (`/api/v1/admin/lines`). Deactivation is permanent retirement:
  there is no reactivation, and a deactivated stop or line can no longer be updated (`422 STOP_NOT_ACTIVE`,
  `422 LINE_NOT_ACTIVE`, new). Temporary closures stay disruptions of type diversion (FEAT-CORE-06).
- Add staff list endpoints `GET /api/v1/admin/stops` and `GET /api/v1/admin/lines` with an optional `status`
  filter, returning deactivated items as well. The public lists (FEAT-CORE-05) stay active-only.
- Consistency rules (FR-NET-05):
  - names and codes are trimmed, and blank values are rejected;
  - line codes are unique regardless of case and stored as entered;
  - every stop has a latitude and a longitude;
  - a sequence may not name the same stop twice in a row; non-adjacent repeats (circular and out-and-back lines)
    are accepted;
  - every stop of a sequence exists and is active;
  - every stop of a sequence has an integer `travel_minutes` from `0` to `1440` (24 h): `0` for the first stop, and
    for each later stop at least the previous stop's value (equal is allowed). Otherwise `400 VALIDATION_ERROR`.
    The upper bound keeps a departure (`00:00`-`23:59`, FEAT-CORE-04) plus travel time within `47:59`.
- A stop is in use, and cannot be deactivated (`422 STOP_IN_USE`), while it is in the sequence of an active line,
  a scheduled trip still has to serve it or use it as an alternative stop, or a planned or active disruption
  names it as an alternative stop.
- A line cannot be deactivated while it has scheduled trips that have not finished running (`422 LINE_IN_USE`,
  new). Staff withdraw its schedules first (FEAT-CORE-04).
- This change writes no schedule, trip or stop time. How a line edit reaches schedules and trips is part of
  FEAT-CORE-04: trips are generated from departure plus travel times, and a line edit recomputes future trips that
  have not started.
- A line's code is fixed at creation; an update naming `code` is rejected with `400 VALIDATION_ERROR`. A line that
  needs another code is a new line: staff create it, move its schedules (FEAT-CORE-04), then deactivate the old
  one. Line names, stop names and coordinates stay editable; past trips, tickets and validations refer to them by
  id and show their current values (FR-NET-07, TD-011).
- A network write that waits longer than its lock timeout for a row another network write holds answers
  `409 CONCURRENT_CHANGE` (new) and changes nothing; a slow or unreachable database stays `503
  DEPENDENCY_UNAVAILABLE` (TD-012).
- Repeating a deactivation returns the current state; an update that changes nothing, travel times included,
  returns the current state. Neither produces an event. A change of travel times only is an update with one
  `core.line.updated` event.
- Every change writes its `core.stop.*` or `core.line.*` event to the outbox in the same transaction. Publishing
  from the outbox stays with FEAT-CORE-07.
- Concurrent writes are serialized by row locks so that no active line ever holds a deactivated stop.
- Contract: the six operations are marked implemented; `deactivateLine` gains `422 LINE_IN_USE`; `updateLine`
  gains `422 LINE_NOT_ACTIVE` next to `STOP_NOT_ACTIVE`; `updateStop` gains `422 STOP_NOT_ACTIVE`; the two staff
  list operations are added; stop coordinates become required; `LineInput` and `LineUpdate` take
  `stops: [{stop_id, travel_minutes}]` instead of `stop_ids`, and the Line snapshot's stops gain `travel_minutes`;
  `LineUpdate` no longer takes `code`, so `updateLine` loses `409 LINE_CODE_TAKEN`; `updateStop`,
  `deactivateStop`, `createLine`, `updateLine` and `deactivateLine` gain `409 CONCURRENT_CHANGE`.
  Because no client sends stops or lines yet, the stricter stop input and the new line input are coordinated in this
  change rather than versioned. The changed Stop and Line snapshots are new `stop-v2` and `line-v2` schemas, and
  `core.stop.*` and `core.line.*` events move to `event_version` 2; the v1 schemas stay unchanged, as the event
  compatibility gate from #102 requires (TD-013).
- Out of scope: reactivation, public network reads (FEAT-CORE-05), schedules and the effect of line changes on
  schedules and trips (FEAT-CORE-04), the outbox relay
  (FEAT-CORE-07), audit trail of staff changes (FEAT-CORE-08), optimistic locking of line edits, versioned or
  effective-dated names and coordinates (FR-NET-07 is met by stable ids and fixed line codes, TD-011; to be agreed
  with the team on #50).

## Capabilities

### New Capabilities

- `network-management`: staff management of stops and lines with their stop sequence and travel times, the
  consistency rules of network data, and the network change events written to the outbox (FR-NET-01, FR-NET-02,
  FR-NET-05, FR-NET-06 for stops and lines, FR-NET-07).

### Modified Capabilities

None. The rules in `platform-foundation` (database constraints, per-event-type schemas, event routing of
`core.stop.#` and `core.line.#` to notification) already cover what this change relies on.

## Impact

- **core** (owner of `network-management`): new `core/network/` module (handler, service, repository) registered
  in `core/app.py`, reusing `require_auth("staff")` and `Outbox.append`.
- **Migration**: `008` adds a unique index on `lower(code)` of `lines`, CHECK constraints that names and codes are
  stored trimmed, `NOT NULL` on stop latitude and longitude, and `line_stops.travel_minutes INTEGER NOT NULL CHECK
  (travel_minutes BETWEEN 0 AND 1440)`. The rule that travel times never decrease along a sequence spans rows, so the service
  enforces it. Additive for the previous release, which never writes stops, lines or `line_stops`, so no backfill
  is needed. The rollback file drops all of them, and it refuses to run while any line has a stop sequence,
  because dropping `travel_minutes` would lose data. The recovery path keeps `008` applied (design, Migration
  Plan).
- **contracts/**: `openapi/core-v1.yaml` (six operations implemented, `LINE_IN_USE`, `LINE_NOT_ACTIVE`,
  `STOP_NOT_ACTIVE` on `updateStop`, two admin list operations,
  `StopInput` requires coordinates, `STOP_IN_USE` description, `LineInput` and `LineUpdate` take `stops` with
  `travel_minutes` (integer, 0 to 1440), `updateLine` no longer mentions outdated schedules, `LineUpdate` without `code`, `CONCURRENT_CHANGE` on the five
  operations that lock rows, stop and line responses referencing the v2 data schemas); new
  `schemas/stop-v2.schema.json` (coordinates required) and `schemas/line-v2.schema.json` (stops require
  `travel_minutes`, integer, 0 to 1440); new `events/core.stop.{created,updated,deactivated}-v2.schema.json` and
  `events/core.line.{created,updated,deactivated}-v2.schema.json` referencing them; `README.md` layout table lists
  the v2 schemas. `stop-v1`, `line-v1` and the v1 event schemas stay unchanged until notification has moved
  (TD-013), as the event compatibility gate from #102 requires.
- **Events**: `core.stop.created`, `.updated`, `.deactivated`; `core.line.created`, `.updated`, `.deactivated`
  are written to the outbox with `event_version` 2 (TD-013), delivered once FEAT-CORE-07 adds the relay.
- **shared**: `platform_common.events.event_envelope` gains an `event_version` argument that defaults to `1`, so
  other producers are unchanged.
- **ticketing**: not affected (binds only `core.trip.#`).
- **notification**: no code change in this change; it binds network events and receives them once the relay
  exists. Owner is informed of the non-nullable coordinates and of `travel_minutes` in line snapshots. Before
  FEAT-CORE-07 publishes network events, notification must accept `core.stop.*` and `core.line.*` v2: its worker
  (#86) keeps one validator per event type and version, and its contract (#84) refers to `line-v2` and `stop-v2`
  (TD-013).
- **web**: no code change; FEAT-WEB-06 (#61) builds the staff network screens against these endpoints. Its line
  form needs a travel time for each stop (`0` for the first, never decreasing, at most `1440`) and sends `stops` instead of
  `stop_ids`; a line's code is shown but not editable after creation; on `409 CONCURRENT_CHANGE` the client offers
  a retry. Suggested for web: ask staff to confirm before saving a sequence that repeats a stop.
- **FEAT-CORE-04**: publishing a schedule must lock its line and check that it is active, so a line cannot be
  deactivated while one of its schedules is being published. Schedules hold only departure times; trips are
  generated from departure plus the line's travel times, and a line edit recomputes future trips that have not
  started. Departures are limited to `00:00`-`23:59` of the service day; with travel times of at most `1440`,
  every stop time stays within `47:59`, the bound of `trip_stop_times.local_minutes` in `006_trips.sql`. That modifies the rule recorded with `platform-foundation` that a trip's `scheduled_at` never changes
  (TD-008 of `add-core-schema-and-contracts`, comment in `006_trips.sql`). It also decides what becomes of
  `schedule_stops` and `schedules.outdated` (TD-005 of that change), which this change no longer writes.
- **FEAT-CORE-06**: registering or updating a diversion must lock its alternative stops and check that they are
  active, so a stop cannot be deactivated while a diversion naming it is being saved.
- **Tests**: unit tests for the network service rules; integration tests against PostgreSQL for the endpoints,
  migration `008` constraints and its guarded rollback, and the concurrent deactivation race; contract tests of
  responses and outbox events against `core-v1.yaml` and the event schemas.
- **Documents**: README section on managing the network as staff. No ADR: no project-wide decision, component or
  technology is added.
- **Deployment configuration**: none; migration `008` runs in the existing core migrate step.
