# Proposal

## Why

Staff can build the network (FEAT-CORE-03), but core still has no schedules and no trips: nothing tells passengers
when a bus runs (FEAT-CORE-05), and ticketing has no trips to validate tickets against or to count occupancy on.
This change (FEAT-CORE-04, issue #51) lets staff define schedules and when they apply, and generates the trips
from them.

It builds on the model decided in the exploration for #51, which CORE-03 prepared with travel times on line stops.
A schedule holds only departure times and capacities, and a trip's stop times are its departure plus the line's
travel times. A line edit then flows into every trip that has not started. The old model copied the stop sequence
into each schedule with a time at every stop, so it could only mark schedules `outdated` for staff to rebuild.

Requirements: FR-NET-03 (Must), FR-NET-04 (Must), FR-NET-05 (Should), FR-NET-06 (Must), FR-NET-07 (Should),
FR-OCC-01 (Must), FR-HIS-01 (Must), NFR-DAT-03 (Must), NFR-SEC-01 (Must), NFR-ARC-04 (Must), NFR-REL-02 (Must),
NFR-REL-03 (Must), NFR-COM-06 (Must)

## What Changes

- **Template trips are departures.** A template trip is a departure from `00:00` to `23:59` of the service day
  plus a capacity. Its stop times are computed: departure plus each stop's `travel_minutes`, never above `47:59`
  because travel times are at most `1440`. Two template trips of one schedule may share a departure (a double
  run).
- **Staff schedule endpoints** (`/api/v1/admin/schedules`): create a draft, list, read, publish and withdraw.
  Lifecycle `draft -> published -> withdrawn`:
  - Withdrawing a draft discards it: it becomes `withdrawn` and writes no event.
  - Repeating a publish or a withdrawal answers `200` with the current state and writes no event.
  - Publishing a withdrawn schedule answers `422 SCHEDULE_STATE_INVALID`.
  - Publishing a schedule whose window lies entirely in the past answers `422 INVALID_SCHEDULE`.
  - Publishing for a deactivated line answers `422 LINE_NOT_ACTIVE`.
  - An overlap with a published schedule of equal priority answers `409 SCHEDULE_CONFLICT`.
- **Generation at publish.** Publishing generates the trips of the whole window (TD-003 of
  `add-core-schema-and-contracts`). It never generates trips for days already past, or for runs of today that
  have already departed.
- **Reconciliation.** Publishing and withdrawing share one reconciliation of a line's days. It picks the winning
  schedule of each day by priority, so stacked schedules work. On each day:
  - trips of schedules that no longer win, and that have not started, are withdrawn;
  - withdrawn trips of the winner are reinstated with their `trip_id`;
  - missing trips of the winner are generated.
- **Line edits recompute trips.** A change of a line's stops or travel times recomputes, in place, every
  `scheduled` trip of the line that has not started, keeping its `trip_id` and capacity. A trip has not started
  while its first stop's `expected_at` is after now. Withdrawn trips are recomputed when they are reinstated.
  One shared function computes stop times for generation, recompute and reinstatement. FEAT-CORE-06 adds the
  disruption effects to it.
- **A started trip's scheduled times never change.** Until now this rule said `scheduled_at` never changes at all
  (TD-008 of `add-core-schema-and-contracts`). It was recorded only in that design and in a comment in
  `006_trips.sql`, never as a requirement.
- **Capacity override** (`PUT /api/v1/admin/trips/{trip_id}/capacity`): sets the capacity of one `scheduled`
  trip that has not started, and writes `core.trip.updated`. A withdrawn, cancelled or started trip answers
  `422 TRIP_STATE_INVALID` (new code). Setting the same capacity again changes nothing.
- **Events**, each written to the outbox in the change's transaction:
  - `core.schedule.published` and `core.schedule.withdrawn`;
  - `core.trip.scheduled` for each generated or recomputed trip (ticketing only);
  - `core.trip.withdrawn` and `core.trip.reinstated` from reconciliation;
  - `core.trip.updated` for a capacity override.

  A line edit stays one `core.line.updated` for notification. Its recomputed trips go to ticketing only.
- **Contracts**, coordinated in this change rather than versioned, because no client uses these shapes yet and no
  schedule event has been published:
  - `ScheduleInput.trips[]` becomes `{departure, capacity}`.
  - `ScheduleDetail.stops` is removed.
  - `TemplateTrip` gains `departure`, and its `stop_times` are computed, each with its `stop_id`. This also changes
    the trips of `Timetable` (FEAT-CORE-05).
  - The Schedule summary drops `outdated`. It becomes `schedule-summary-v2`, and the schedule events move to
    `event_version` 2, because the event compatibility gate (#102) refuses a removed field under version 1.
  - `createSchedule` and `publishSchedule` gain `422 LINE_NOT_ACTIVE`.
  - `overrideTripCapacity` gains `422 TRIP_STATE_INVALID`.
  - The six schedule and capacity operations are marked implemented.
- **Retired data.** `schedule_stops`, `schedule_trip_stop_times` and `schedules.outdated` are no longer written or
  read. They are dropped in a later release, because migrations stay compatible with the previous release.
- **Out of scope:**
  - editing a draft (staff withdraw it and create a new one);
  - the public timetable and trip consultation (FEAT-CORE-05);
  - disruption effects on generated or recomputed trips (FEAT-CORE-06);
  - the outbox relay (FEAT-CORE-07);
  - a rolling generation job, which is recorded as a follow-up (design, TD-010).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network-management`: adds requirements for:
  - draft, published and withdrawn schedules with departure-based template trips (FR-NET-03, FR-NET-04);
  - trip generation and priority reconciliation (FR-NET-04, FR-NET-05);
  - recomputing unstarted trips after a line edit (FR-NET-07);
  - trip capacity and its override (FR-OCC-01);
  - the schedule and trip events (FR-NET-06).

  It is created by `add-network-management` (FEAT-CORE-03), which is archived before this change. This change
  only adds requirements to it.

  FR-OCC-01 belongs here, not in an `occupancy` capability, even though the naming rule points there. The
  `occupancy` capability belongs to ticketing, but core owns capacity: it is planned on the template trip, copied
  to each trip and overridden by staff in the same schedule work.
- `platform-foundation`: adds the rule that a trip's stop sequence, local times and `scheduled_at` are fixed once
  the trip has started, and may be recomputed before. This replaces the earlier design rule that `scheduled_at`
  never changes.

## Impact

- **core** (owns `network-management` and the trip data in `platform-foundation`):
  - a new `core/schedules/` module (handler, service, repository), registered in `core/app.py`;
  - a shared stop-time function and a trip planner (generate, reconcile, recompute) used by schedules and by
    `core/network/service.py`, whose `update_line` now recomputes trips;
  - the capacity override, added to `core/trips/`.
- **Migration** `009_schedule_departures.sql`:
  - adds `schedule_trips.departure_minutes INTEGER NOT NULL CHECK (departure_minutes BETWEEN 0 AND 1439)`;
  - stays compatible with the previous release, which never writes `schedule_trips`, so `NOT NULL` needs no
    backfill;
  - its rollback refuses while template trips exist, because dropping their departures would lose them. The
    recovery path keeps `009` applied (design, Migration Plan).
- **contracts/**:
  - `openapi/core-v1.yaml`: `ScheduleInput`, `TemplateTrip`, `TemplateStopTime`, `ScheduleDetail` and the
    descriptions of the six FEAT-CORE-04 operations; `422 LINE_NOT_ACTIVE` on `createSchedule` and
    `publishSchedule`; the new `TripStateInvalid` response;
  - new `schemas/schedule-summary-v2.schema.json` without `outdated`, and new
    `events/core.schedule.{published,withdrawn}-v2.schema.json` referencing it; the v1 schemas stay unchanged.
- **Events**: `core.schedule.published`, `.withdrawn`; `core.trip.scheduled`, `.withdrawn`, `.reinstated`,
  `.updated`. They are written to the outbox and delivered once FEAT-CORE-07 adds the relay. Routing is
  unchanged: `core.trip.scheduled` goes to ticketing only.
- **ticketing**: no code change. It receives `core.trip.scheduled` again for a recomputed trip with the same
  `trip_id` and a newer `updated_at`, and replaces its copy. Its owner is informed of this, and that
  `testsupport/core_seed.py`, used by ticketing's core trip contract test, now writes template trips with a
  departure.
- **notification**: no code change in this change. Core writes the schedule events with `event_version` 2, which
  notification must accept before the outbox relay (FEAT-CORE-07) publishes them: a coordinated follow-up with
  its owner. A line edit reaches it once, as `core.line.updated`, not as one event per trip.
- **web**: no code change. FEAT-WEB-06 (#61) builds the staff schedule screens against the new `ScheduleInput`,
  and FEAT-CORE-05 serves `Timetable` with the new `TemplateTrip`.
- **FEAT-CORE-06**: adds the disruption effects to the shared stop-time function, so that generation, recompute
  and reinstatement apply registered disruptions.
- **FEAT-CORE-07**: the rolling generation job will share its periodic loop and needs an ADR (follow-up).
- **Tests**:
  - unit tests for stop times (past midnight, Lisbon's DST changes on 2026-10-25 and 2027-03-28), winner
    selection and the schedule rules;
  - integration tests against PostgreSQL for the endpoints, generation, reconciliation, recompute, the
    capacity override, the concurrent publish and line-edit races, and migration `009` with its guarded
    rollback;
  - contract tests of responses and outbox events against `core-v1.yaml` and the event schemas.
- **Documents**: a README section on schedules for staff. No ADR in this change. The rolling job's ADR comes
  with it later.
- **Deployment configuration**: none. Migration `009` runs in the existing core migrate step.
