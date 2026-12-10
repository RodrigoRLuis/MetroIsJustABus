# Tasks

The acceptance and failure tests carry the names given below. They live in these files:

- unit tests with fake stores and an injected clock (`testsupport/clock.py`): `core/tests/test_schedule_service.py`,
  `core/tests/test_trip_window.py` (new), `core/tests/test_trip_api.py`, `core/tests/test_worker.py`;
- tests against real PostgreSQL: `core/tests/integration/test_trip_window.py` (new),
  `core/tests/integration/test_schedule_endpoints.py`, `core/tests/integration/test_trip_endpoints.py`,
  `core/tests/integration/test_consultation_performance.py`;
- contract tests: `tests/test_contracts.py`;
- web tests: `web/src/api/coreNetwork.test.ts`, `web/src/consultation/consultation.test.tsx`.

No test sleeps or reads the real clock. Run the integration tests with this session's own container names and
ports (`TEST_PG_CONTAINER`, `TEST_MQ_CONTAINER` and their ports overridden), so parallel sessions are not killed.

## 1. Planner: generation limited to the window

- [x] 1.1 In `core/schedules/planner.py`, add `TRIP_WINDOW_DAYS = 7` and a `window_end(now)` helper. In
  `core/schedules/service.py`, make `publish` and `withdraw` reconcile and lock only
  `valid_from` to `min(valid_to, window_end(now))`. Update the `publishSchedule` and `withdrawSchedule`
  descriptions in `contracts/openapi/core-v1.yaml`. Verify with unit tests:
  - `test_fr_net_03_publication_generates_only_the_window` (the spec's 9-trip example);
  - `test_fr_net_03_schedule_starting_after_the_window_generates_nothing`;
  - `test_fr_net_04_override_after_the_window_changes_no_stored_trip`;
  - `test_fr_net_07_withdrawal_reconciles_only_the_window`;
  - `test_nfr_dat_03_window_end_follows_lisbon_date_in_summer_time`.

  (Refs: FR-NET-03, FR-NET-04, FR-NET-07, NFR-DAT-03, TD-001, TD-003)
- [x] 1.2 Rewrite the scenarios of `test_schedule_endpoints.py` that count trips over windows longer than 7 days,
  so that they expect the window. Add `test_fr_net_03_dst_trips_generated_when_window_reaches_them`, which
  publishes on `2027-03-22` and advances the clock to `2027-03-29`. Verify `make test-integration` passes for the
  schedule and trip endpoint files. (Refs: FR-NET-03, NFR-DAT-03, TD-003)

- [x] 1.3 Raise the schedule window limit to 366 days (TD-009):
  - in `contracts/openapi/core-v1.yaml`, change the 90-day mentions in `createSchedule` and `INVALID_SCHEDULE`;
  - set `MAX_WINDOW_DAYS = 366` in `core/schedules/service.py`;
  - add `core/migrations/013_schedule_window_year.sql` and its rollback, which replace `schedules_window_check`.
    The rollback must refuse, changing nothing, while a schedule spans more than 90 days.

  Verify with these tests:
  - `test_fr_net_04_schedule_for_a_whole_year_accepted` and
    `test_fr_net_04_window_over_366_days_rejected` (unit and integration);
  - `test_fr_net_05_database_rejects_window_over_366_days`;
  - `test_fr_net_05_window_migration_rollback_and_reapply`;
  - `test_fr_net_05_window_migration_rollback_refused_while_longer_schedule_exists`.

  Also verify `python -m pytest tests/test_contracts.py` and `make test-integration` pass.
  (Refs: FR-NET-04, FR-NET-05, NFR-ARC-04, TD-009)

## 2. The `trip-window` worker task

- [x] 2.1 Add `core/trip_window.py` with the `TripWindow` task of TD-002:
  - `name` `trip-window`, `interval` 3,600 s;
  - `expected_errors` `DependencyUnavailable` and `ConcurrentChange`;
  - a queue of active lines with a published schedule covering the window, one line per `run_once`, in one
    transaction: line lock, trip locks, now, `reconcile`, commit;
  - one log line per pass.

  Register it in `core/worker.py` after `outbox-relay`. Verify with unit tests:
  - `test_fr_net_03_new_day_enters_the_window`;
  - `test_fr_net_03_window_day_with_trips_past_midnight`;
  - `test_nfr_com_06_repeated_window_run_creates_nothing`;
  - `test_fr_net_03_missed_runs_are_made_up_within_the_window`;
  - `test_fr_net_03_deactivated_line_gets_no_trips`;
  - `test_nfr_com_06_lock_wait_on_line_is_retried_with_backoff`;
  - `test_worker_runs_trip_window_after_relay`.

  (Refs: FR-NET-03, FR-NET-04, NFR-COM-06, NFR-PRF-03, TD-002)
- [x] 2.2 Add `core/tests/integration/test_trip_window.py` against PostgreSQL:
  - `test_fr_dis_04_day_enters_window_inside_cancellation`, which checks the trips are generated cancelled,
    linked to the cancellation, with `core.trip.scheduled` carrying `cancelled`;
  - `test_fr_net_04_holiday_override_wins_day_entering_window`;
  - `test_fr_net_03_no_trip_stored_after_the_window`, which publishes, overrides and withdraws schedules over
    simulated days;
  - `test_nfr_com_06_publication_concurrent_with_window_run_no_duplicate`, using two connections, which checks
    at most one trip per template trip and day;
  - `test_nfr_com_06_window_run_rolls_back_when_database_stops`, which checks nothing partial is committed and
    the next run completes.

  Verify `make test-integration` passes. (Refs: FR-NET-03, FR-NET-04, FR-DIS-04, FR-DIS-05, NFR-COM-06, TD-002)
- [x] 2.3 Add `python -m core.trip_window --through-schedule-end`, the rollback command of the Migration Plan,
  which calls `reconcile` for every active line up to the end of its published schedules. Verify
  with `test_fr_net_03_through_schedule_end_generates_whole_schedule` (integration). (Refs: FR-NET-03, TD-003)
- [x] 2.4 Write `docs/adr/015-rolling-trip-window.md`, covering:
  - the window, the task and the missed-run behaviour;
  - projected trips;
  - the limits on staff actions after the window;
  - why shortening the window on a system that already has trips would notify followers (TD-003 risks);
  - the rollback runbook.

  Update the line on rolling generation in ADR-013's Context. Check ADR numbering against `main` and open PRs.
  Verify that the ADR links resolve. (Refs: FR-NET-03, NFR-MNT-03, TD-007)
- [x] 2.5 Update ADR-015 after the review of PR #168:
  - decision 5: projected trips also cover the days the window has entered but not generated yet (TD-004);
  - Consequences: a line that fails on every run stops the pass, with the follow-up issue's number
    (design Risks, NFR-AVL-02);
  - the numbering note: #160 now also proposes 015.

  Verify that the ADR links resolve. (Refs: FR-INF-05, NFR-AVL-02, NFR-MNT-03, TD-004, TD-007)
- [x] 2.6 The team reviews ADR-017 (written as ADR-015) on PR #168. On an approving review by a non-author, set its Status to
  Accepted and record the reviewer and date in review.md, closing the DEFERRED row of 2.4. Just before merge,
  check the number against `main` and #160 again, and renumber if #160 has taken 015. (Refs: NFR-MNT-03, TD-007)

## 3. Projected trips in `GET /api/v1/trips`

- [x] 3.1 Contract first: in `core-v1.yaml`, add the `include_projected` parameter, the `ProjectedTrip` schema,
  `TripPage.items` as `oneOf: [Trip, ProjectedTrip]`, and the order, cursor and `400` rules of TD-005. Add
  `test_fr_inf_05_list_trips_contract_declares_projected_trips` and run the event-compatibility gate, which must
  show no event schema change. Verify `python -m pytest tests/test_contracts.py` passes.
  (Refs: FR-INF-05, NFR-COM-03, NFR-COM-08, TD-005)
- [x] 3.2 Add `TripPlanner.project(line_id, first, last, now)` (TD-004) and the `TripProjection` protocol injected
  into `TripService`. Implement the stored-then-projected paging with cursor version 2 and the parameter checks in
  `core/trips/api.py`. Verify with unit tests:
  - `test_fr_inf_05_projected_trips_after_the_window`;
  - `test_nfr_com_08_list_unchanged_without_include_projected`;
  - `test_fr_dis_04_projected_trip_inside_cancellation`;
  - `test_fr_dis_05_projected_trip_inside_diversion`;
  - `test_nfr_dat_03_projected_trip_across_dst_and_past_midnight`;
  - `test_fr_inf_05_override_after_the_window_projected`;
  - `test_fr_inf_05_projection_matches_what_the_window_later_generates` (project a day, advance the clock until
    the day enters the window, run the task, and compare);
  - `test_fr_inf_05_no_projection_without_winning_schedule_or_on_deactivated_line`;
  - `test_fr_inf_05_projected_trips_at_a_stop`;
  - `test_fr_inf_05_projected_paging_yields_each_trip_once`;
  - `test_fr_inf_05_include_projected_requires_service_day_to_and_no_updated_since`.

  (Refs: FR-INF-04, FR-INF-05, FR-INF-07, FR-DIS-04, FR-DIS-05, NFR-COM-08, TD-004, TD-005)
- [x] 3.3 In `test_trip_endpoints.py` against PostgreSQL, add:
  - `test_fr_inf_05_projected_trips_paged_after_stored_trips_end_to_end`, with every response validated against
    `core-v1.yaml`;
  - `test_fr_inf_05_schedule_published_while_paging_projected_trips`;
  - `test_nfr_prf_01_projection_answers_503_when_database_unavailable`.

  Verify `make test-integration` passes. (Refs: FR-INF-05, NFR-PRF-01, TD-005)
- [x] 3.4 Add the projected read (31 days of one line from day 8 on, `limit` 100) to
  `tests/performance/consultation_load.py`. The nominal seed needs no change, because projection reads no stored
  trips. Add a
  query-plan check for it in `test_consultation_performance.py`. Verify that `make test-performance` reports its
  p95 under 200 ms on the compose stack, recorded in review.md. (Refs: NFR-PRF-01, NFR-PRF-05, TD-008)
- [x] 3.5 Contract first: in `core-v1.yaml`, reword the `listTrips` description and the `include_projected`
  parameter to TD-005's revised rule: projected trips for the requested days from today, within the window only
  the template trips not stored yet, and no item listed both ways. Verify `python -m pytest tests/test_contracts.py`
  passes, incl. `test_fr_inf_05_list_trips_contract_declares_projected_trips`. (Refs: FR-INF-05, NFR-COM-03, TD-005)
- [x] 3.6 In `TripPlanner.project`, project each day from today: the winner's template trips with no stored trip
  on the day and a first stop after now, sharing `_missing`'s rule, and reading stored trips' keys only for days
  within the window. In `TripService.list_trips`, start the projected part at `max(service_day_from, today)`,
  after the stored read. Verify with unit tests, and that the tests of 3.2 still pass:
  - `test_fr_inf_05_day_entered_window_projected_until_generated`;
  - `test_fr_inf_05_worker_down_days_projected`;
  - `test_fr_inf_05_departed_run_of_ungenerated_today_not_projected`;
  - `test_fr_inf_05_response_never_lists_a_trip_stored_and_projected`.

  (Refs: FR-INF-05, FR-NET-03, NFR-DAT-03, TD-004, TD-005)
- [x] 3.7 In `test_trip_endpoints.py` against PostgreSQL, add:
  - `test_fr_inf_05_gap_day_projected_then_stored_end_to_end`, which moves the clock past Lisbon midnight,
    lists the new day, runs the task and lists it again, with every response validated against `core-v1.yaml`;
  - `test_fr_inf_05_window_run_while_paging_projected_trips`.

  Extend `test_nfr_prf_01_projected_trip_read_uses_no_large_table_scan` to a projected read within the window.
  Verify `make test-integration` passes and `make test-performance` keeps the projected read's p95 under 200 ms.
  The p95 part is DEFERRED by the user's decision on 2026-12-10 (review.md's Deferred table, issue #185); the
  task is done on the integration tests alone. (Refs: FR-INF-05, NFR-PRF-01, TD-005, TD-008)

## 4. Web

- [x] 4.1 In `web/src/api/coreNetwork.ts`, add the `ProjectedTrip` type and the `includeProjected` option, and
  merge projected items by `schedule_trip_id` and `service_day`. Verify with
  `fr_inf_05 merges projected trips by template trip and day` in `coreNetwork.test.ts`. (Refs: FR-INF-05, TD-006)
- [x] 4.2 In `LinePage.tsx`, request projected trips and show them marked as planned, without a link, with their
  line and stop disruptions highlighted. The labels go in the translation files. Change
  `staff.schedule.publishQuestion` to the window wording. Verify with these tests in `consultation.test.tsx`, and
  check that the staff pages' calls still omit the parameter:
  - `fr_inf_05 shows projected trips of a later date without a link`;
  - `fr_inf_04 asks for projected trips with the picked date`;
  - `fr_net_03 publication confirmation states the rolling window`.

  (Refs: FR-INF-04, FR-INF-05, FR-INF-07, FR-NET-03, TD-006)

- [x] 4.3 Set `MAX_WINDOW_DAYS = 366` in `web/src/staff/rules.ts`, and change the 90-day texts
  (`staff.error.invalidSchedule`, `staff.rule.windowLength`, `staff.schedules.windowHint`) in `en.ts` and `pt.ts`.
  Verify with `fr_net_04 accepts a one-year window and rejects 367 days` in `web/src/staff/staff.test.tsx`.
  (Refs: FR-NET-04, FR-NET-05, TD-009)

## 5. Integration checks and evidence

- [x] 5.1 Measure again the publication time for a line with 60 runs a day and 25 stops (and 10 stops) with the
  PR #98 method: a scratch test, deleted after the run, that times `POST .../publication` and a line edit through
  `create_app`. Record the times next to those of `add-schedules-and-trips` in review.md.
  (Refs: NFR-PRF-03, TD-008)
- [x] 5.2 Run `make lint`, `make test`, `make test-integration`, the web tests and build, and
  `openspec validate add-rolling-trip-generation --strict` with both the local CLI and
  `npx -y @fission-ai/openspec@latest`, naming each version. Verify every command exits 0.
  (Refs: NFR-MNT-01, NFR-MNT-02)
- [x] 5.3 Write `review.md` in the change folder: each claim with the command, exit code and a PASS or DEFERRED
  verdict, and a reason and follow-up for each DEFERRED. (Refs: NFR-MNT-01)
- [x] 5.4 Run the commands of 5.2 again and append their rows, and those of 2.5 to 3.7, to `review.md`.
  (Refs: NFR-MNT-01, NFR-MNT-02)

## Workflow follow-up

- Open two issues with the team's agreement: an alert for `core-worker` (linked to #141), and moving a line
  that fails on every `trip-window` run to the end of the pass (NFR-AVL-02). Cite them in ADR-017 (2.5) and
  review.md.

- The PR needs green CI, one approval from a non-author, and the web owner's approval for the web and contract
  changes.
- Archive the change as the last commit of the implementation PR, when a human asks.
