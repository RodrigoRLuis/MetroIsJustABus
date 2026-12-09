# Proposal

## Why

Passengers can consult disruptions (FEAT-CORE-05), but nothing can create one: the five staff operations in
`contracts/openapi/core-v1.yaml` are `x-implemented: false`, and the trip columns `expected_at`, `not_served`,
`alternative_stop_id` and `trips.status = cancelled` are never written. Delays, cancellations and diversions
therefore never reach the timetable, the departures, ticketing's trip copy or notification. This change
(FEAT-CORE-06, issue #53) lets staff register, update, resolve and withdraw disruptions, and makes core apply
their effects to trips: when a disruption is written, and whenever the trip planner generates, recomputes or
reinstates a trip.

It also gives staff the list they pick a disruption from (issue #123): every disruption in any status, filtered by
status, line, stop and period, which is how resolved disruptions stay available as history. FEAT-CORE-08 answers
#124 with per-resource staff reads (option b); this list is the one for disruptions.

Requirements: FR-DIS-01 (Must), FR-DIS-02 (Must), FR-DIS-03 (Should), FR-DIS-04 (Must), FR-DIS-05 (Should),
FR-DIS-06 (Must), FR-DIS-07 (Should), FR-INF-07 (Must), FR-NET-06 (Must), FR-HIS-01 (Must), FR-HIS-02 (Should),
FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-06 (Must), NFR-REL-01 (Must), NFR-REL-02 (Must), NFR-DAT-03 (Must)

## What Changes

- **Five staff operations in core**, all requiring role `staff`:
  - `registerDisruption`: a delay names one trip, the stop sequence it starts from and the minutes. A
    cancellation names lines or specific trips. A diversion names lines and the stops not served, each with an
    optional alternative stop. Core fills in the affected lines and trips.
  - `previewDisruption`: same body and validation, returns the lines, stops and trips that would be affected,
    and writes nothing.
  - `updateDisruption`: changes `description`, `ends_at` or `delay_minutes` only. The type and scope never change;
    a different scope is a withdrawal plus a new registration.
  - `resolveDisruption`: sets `resolved_at`, which ends the effective window. The disruption stays as history.
  - `withdrawDisruption`: sets `withdrawn_at` and reverts the effects that have not yet happened.
- **Two staff reads of disruptions**, role `staff`:
  - `listAdminDisruptions` (`GET /api/v1/admin/disruptions`): every disruption in any status (planned, active,
    resolved, withdrawn), as `disruption-v1` snapshots. Optional filters `status`, `line_id`, `stop_id` and a period
    `from`/`until` of UTC instants. Ordered by `starts_at` descending, then `disruption_id`, in pages linked by an
    opaque cursor, as `GET /api/v1/trips`.
  - `getAdminDisruption` (`GET /api/v1/admin/disruptions/{disruption_id}`): one disruption in any status, or
    `404 DISRUPTION_NOT_FOUND`.
  - A disruption is in a period when its window overlaps `[from, until)`: from `starts_at` to the earliest of
    `ends_at`, `resolved_at` and `withdrawn_at`, open-ended when none is set. One withdrawn or resolved before it
    started is listed in the period holding its `starts_at`.
  - A bad filter, or `from` not before `until`, answers `400 VALIDATION_ERROR`.
- **Effects are rebuilt, never patched.** One pure function computes a trip's status and stop times from its
  planned stop times and every disruption that applies to it. Disruption writes and the trip planner (generation,
  reconciliation, recompute after a line edit) both call it, so a line edit or a schedule change never erases a
  delay, a cancellation or a diversion, and the order of operations does not matter.
- **When a disruption applies:**
  - the effective window runs from `starts_at` to the earlier of `ends_at` and `resolved_at`, and is empty once
    withdrawn. Matching always uses `scheduled_at`, which never changes;
  - a line-wide cancellation cancels trips whose first stop is scheduled inside the window;
  - a diversion marks a named stop `not_served`, with its alternative, on trips of the named lines that are
    scheduled at that stop inside the window;
  - a delay shifts `expected_at` from its stop sequence on; a cancellation that names trips cancels them.
- **History is never rewritten.** Stops already passed keep their stored times; a finished trip never changes; a
  running trip can still be delayed, diverted on its remaining stops, or cancelled.
- **Combined disruptions on one trip:** delays add up, each from its own stop; a delay and a diversion apply
  independently; a cancelled trip keeps its other effects, so withdrawing the cancellation brings it back correct;
  when two diversions name the same stop, the latest registered wins.
- **Events (FR-DIS-06):** one `core.disruption.registered`, `.updated`, `.resolved` or `.withdrawn` per operation,
  plus one trip snapshot event per changed trip with `cause_disruption_id`: `core.trip.cancelled`,
  `core.trip.reinstated` (cancellation removed), `core.trip.delayed` (expected times changed) or
  `core.trip.diverted` (served stops changed). Removing a delay or a diversion sends the same type as applying it.
- **Planned disruptions (FR-DIS-07)** need no scheduler: effects are applied at registration and the status turns
  `active` when the clock passes `starts_at`. No event is sent at the start time.
- **Retried registration is safe:** `registerDisruption` takes an optional `Idempotency-Key`. Repeating a key with
  the same body returns the first `201` without writing; reusing it with another body answers
  `409 IDEMPOTENCY_CONFLICT`.
- **Out of scope:**
  - diversion timing (travel times to and from the alternative stop, a time at the alternative, shifting later
    stops) and listing diverted trips at their alternative stop: follow-up on #53;
  - who registered or changed a disruption (FR-HIS-03), and history reads of other resources: FEAT-CORE-08;
  - an event at a planned disruption's start time;
  - web staff screens (FEAT-WEB-06).

## Capabilities

### New Capabilities

- `disruptions`: staff registration, preview, update, resolution and withdrawal of delays, cancellations and
  diversions; how each type applies to trips; how combined disruptions resolve; the events they produce; the staff
  list and read of disruptions in any status.

### Modified Capabilities

- `network-management`: trip generation, reinstatement and the recompute after a line edit apply the disruptions
  that cover each trip, so a generated trip may be born cancelled or diverted and a recompute keeps delays. The
  capability is created by the unmerged `add-network-management` (#93) and extended by `add-schedules-and-trips`
  (#98); this change archives after both.

## Impact

- **core** (owns `disruptions`; FR-DIS belongs to core):
  - `core/disruptions/`: staff handlers next to the public read, the write service, scope validation, a new pure
    effects module, and repository writes (disruption rows, join tables, idempotency lookups, trip locks);
  - `core/disruptions/`: the staff list and read handlers, their service methods, and the list query (filters,
    period overlap, keyset page);
  - `core/schedules/planner.py` and `core/schedules/repository.py`: apply effects after `stop_times()`, and write
    `not_served` and `alternative_stop_id` with stop times;
  - `core/network/repository.py`: reuses the stop `FOR SHARE` lock and the bounded lock wait for alternative stops.
- **Migration** `010_disruption_registration.sql`: `idempotency_key` and `request_hash` on `disruptions` with a
  unique key, and `trips_named`, which tells a cancellation by trips from one by lines. Additive, nullable or
  defaulted, so the previous release keeps working; a rollback script drops them. The staff reads need no migration.
- **contracts/** `openapi/core-v1.yaml`: `x-implemented: true` on the five operations; the optional
  `Idempotency-Key` header and `409 IDEMPOTENCY_CONFLICT` on registration; `409 CONCURRENT_CHANGE` on registration
  and update; `422 INVALID_DISRUPTION_SCOPE` on update; descriptions of the matching rules; `GET` on
  `/api/v1/admin/disruptions` (`listAdminDisruptions`) and on `/api/v1/admin/disruptions/{disruption_id}`
  (`getAdminDisruption`), with a new `DisruptionPage` component and `400`, `401`, `403`, `404` and `503` responses.
  Backward-compatible. No file in `contracts/schemas/` changes: `disruption-v1`, `trip-v1`, `trip-event-data-v1` and
  every event schema stay as they are.
- **Events:** core starts producing `core.disruption.*`, `core.trip.cancelled`, `.delayed`, `.diverted` and
  `.reinstated` (from a cancellation) through the outbox. Their schemas and queues exist already.
- **ticketing** (consumes `core.trip.*` into its trip copy) and **notification** (consumes `core.disruption.*` and
  `core.trip.*`): no code change; they receive these events for the first time. Their consumers use `updated_at`
  ordering, which this change keeps.
- **web:** no change. It already shows delays, cancellations and diversions from the consultation reads.
- **Tests:** unit tests of the effects function and scope validation (DST and past-midnight cases); integration
  tests against PostgreSQL for every operation, its `400`, `401`, `403`, `404`, `409`, `422` and `503` cases,
  concurrent writes, and the planner re-applying effects; contract tests of responses and of every event written
  against its v1 schema. For the staff reads: handler unit tests (`400`, `401`, `403`), service unit tests,
  integration tests of every status, the period rule (resolved early, withdrawn, withdrawn before its start, DST and
  midnight), the line and stop filters and stable pages, and contract tests of the two operations.
- **testsupport/:** `core_seed.py` seeds disruptions through the staff API where tests need effects.
- **Documents:** README section on disruption management for staff (how to change a delay, how to change a
  scope, how to list disruptions); `docs/broker-topology.md` unchanged.
- **Deployment configuration:** none beyond the migration.
- **Prerequisite:** `origin/feat/add-network-management` has review commits (bounded lock wait,
  `CONCURRENT_CHANGE`, version 2 network events) that #98 and #105 do not have yet. The stack is refreshed before
  implementation starts.
