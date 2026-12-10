# Proposal

## Why

Publishing a schedule generates every trip of its window at once, up to 90 days, in one request. A change to a
line's stops or travel times recomputes every unstarted trip of the line, and each new or changed trip writes one
`core.trip.scheduled` event. For a line with 60 runs a day that is 5,400 trips and 5,400 events per request. On
PR #98 publication took 3.9 s to 26 s depending on the stop count and machine load (review.md of
`add-schedules-and-trips`). The events queue up in front of the notifications behind them (NFR-PRF-03).
TD-010 of `add-schedules-and-trips` deferred a rolling job until core had a periodic loop. `core-worker`
(ADR-013) now provides that loop, and ADR-013 already names this job as one of its tasks. This change is issue
#100.

Requirements: FR-NET-03 (Must), FR-NET-04 (Must), FR-NET-05 (Should), FR-INF-04 (Must), FR-INF-05 (Must), FR-INF-07 (Must),
FR-DIS-04 (Must), FR-DIS-05 (Should), NFR-PRF-01 (Should), NFR-PRF-03 (Should), NFR-COM-06 (Must),
NFR-COM-08 (Should), NFR-DAT-03 (Must)

## What Changes

- **A rolling window of 7 service days.** Core keeps trips generated from today in `Europe/Lisbon` to 6 days
  later. A new `core-worker` task, `trip-window`, runs every hour and reconciles each active line over the
  window. That generates the day that has just entered the window, with its disruption effects and one
  `core.trip.scheduled` per new trip. Each run is idempotent, so a repeated run changes nothing, and a missed
  run is made up by the next one.
- **Trips are stored only within the window, and staff changes still update them immediately.**
  - Publishing or withdrawing a schedule reconciles only the days of the window: which schedule wins, and which
    trips are withdrawn, reinstated or generated. Later days are reconciled when they enter the window.
  - A line edit recomputes stored unstarted trips, and disruption writes rebuild their stored trips, in the same
    transaction as before. Both now touch at most 7 days of trips.
- **Trips not generated yet are calculated from the schedule.** `GET /api/v1/trips` gets an opt-in parameter,
  `include_projected=true`. With it, each requested day from today lists, as projected trips, the trips the
  window will generate there and has not stored yet: every trip of a day after the window, and those of a day
  that has entered the window but that the hourly task has not reached yet (up to an hour after Lisbon midnight,
  or while the worker is down). Each is computed from the winning schedule and the line's current stops, with the effects of the
  disruptions that cover it, by the same planner code. It is marked `projected: true` and has no `trip_id` and no
  `updated_at`, because it is not stored.
  Without the parameter, the list is unchanged, so ticketing, `updated_since` catch-up and the staff screens
  keep seeing stored trips only.
- **Contract:** `listTrips` gets `include_projected`, a `ProjectedTrip` schema and cursor rules for the
  projected part. The `publishSchedule` description states that generation is limited to the window. No event
  schema changes.
- **Web:** the passenger line page asks for projected trips and shows them without a link to a trip page, since
  there is none yet. The trip list merge keys projected trips by schedule trip and service day. The staff
  publication confirmation says that trips are generated for the next 7 days and then day by day.
- **Schedules may span up to one year.** The 90-day limit on a schedule's window existed only because
  publication generated the whole window. It becomes 366 days in core, in the database check (a new migration),
  in the contract and in the web form. `valid_to` stays required.
- **ADR-015** records the window, the job's schedule and missed-run behaviour, and the projected trips.
- **Out of scope:**
  - projected trips in `GET /api/v1/trips/{trip_id}`, in stop departures, in disruption previews or as targets of
    staff actions, all of which need a stored trip;
  - changing the window from a constant into a setting.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network-management`: publication generates trips only within the window; a new rolling generation
  requirement with its failure cases (repeated run, missed run, concurrent publication, database unavailable);
  the schedule window limit raised from 90 to 366 days, in the service and in the database.
- `passenger-information`: `listTrips` can calculate projected trips for the days the window has not generated
  yet, after it or within it; the web line page shows them.

## Impact

- **Owner:** core, for both capabilities (FR-NET and FR-INF areas). Web is affected for the line page and the
  publication text.
- **Code:** `core/schedules/planner.py` (generation limited to the window, projection), `core/schedules/service.py`
  (publish and withdraw), a new `core/trip_window.py` task wired in `core/worker.py`, `core/trips/` (list with
  projection, cursor version 2), `web/src/api/coreNetwork.ts`, `web/src/consultation/LinePage.tsx`,
  `web/src/i18n/`.
- **Contracts:** `contracts/openapi/core-v1.yaml` (`listTrips`, `ProjectedTrip`, the `publishSchedule` and
  `withdrawSchedule` descriptions, and the 366-day window in `createSchedule` and `INVALID_SCHEDULE`).
  No change to `contracts/events/` or `contracts/schemas/`.
- **Events:** `core.trip.scheduled` is now also written by the worker, a few per line and hour instead of
  thousands per request. Consumers already deduplicate and accept it from any writer.
- **Migrations:** `013_schedule_window_year`, which replaces the 90-day window check with a 366-day one. Its
  rollback is refused while a longer schedule exists.
- **Ticketing and notification:** no change. Trips appear in their copies when the window reaches them.
  Ticketing only needs a trip at validation, which is always today.
- **Tests:** unit tests of the planner and the task with an injected clock; integration tests against
  PostgreSQL for the task, publication within the window and projected listing; contract tests for `listTrips`;
  web unit tests for the line page and the merge. Publication time is measured again for 60 runs a day on a
  25-stop line.
- **Documentation:** ADR-015, and ADR-013's Context line on rolling generation.
- **Deployment:** none beyond the new image. `core-worker` gains a task; no new service, variable or healthcheck.
  No trips exist yet outside tests, so nothing generated by the earlier 90-day publication needs handling.
