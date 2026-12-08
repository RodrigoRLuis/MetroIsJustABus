# Tasks

Test names below are the names the acceptance and failure tests carry. They live in these files:

- unit tests of the stop-time function: `core/tests/test_trip_timing.py`;
- unit tests of the schedule service and planner rules, with fake stores: `core/tests/test_schedule_service.py`;
- endpoint, generation and recompute tests against real PostgreSQL:
  `core/tests/integration/test_schedule_endpoints.py`;
- database rule tests: `core/tests/integration/test_core_schema.py`;
- contract tests: `tests/test_contracts.py`.

Tests inject the clock, and none sleeps or reads the real clock. Concurrency tests reuse the barrier pattern of the
TD-007 race tests in `core/tests/integration/test_network_endpoints.py`. The precondition before 1.1, that
`add-network-management` is archived so that `openspec/specs/network-management/spec.md` exists, did not hold:
#93 merged without archiving it, and this branch merges `main`. It is archived in this pull request, as its own
commit before this change's archive (see the workflow follow-up).

## 1. Contracts

- [x] 1.1 Give schedules departures in `contracts/openapi/core-v1.yaml`:
  - add the component `DepartureTime` (`"HH:MM"`, pattern `^([01][0-9]|2[0-3]):[0-5][0-9]$`);
  - make `ScheduleInput.trips[]` `{departure, capacity}`, both required, `additionalProperties: false`;
  - make `TemplateTrip` `{schedule_trip_id, departure, capacity, stop_times}`, and give `TemplateStopTime` a
    required `stop_id`;
  - remove `stops` from `ScheduleDetail`;
  - update the `createSchedule`, `ScheduleDetail` and `Timetable` examples, and replace the copy sentence (TD-005
    of `add-core-schema-and-contracts`) in `createSchedule` with the computed stop times.

  Add `test_fr_net_03_schedule_contract_takes_departures`. It checks that `ScheduleInput` rejects `stop_times`,
  departures `24:00` and `7:15`, and capacity `0`, and accepts two trips at `08:00`, and that `TemplateTrip`
  requires `departure` and `stop_id` in its stop times. Verify `python -m pytest tests/test_contracts.py` passes.
  (Refs: FR-NET-03, FR-NET-05, NFR-COM-08, TD-001, TD-011, TD-012)
- [x] 1.2 Describe the lifecycle in `core-v1.yaml`:
  - `publishSchedule`: generation from today, never for departed runs, and reconciliation; `200` on a repeat;
    `422` for `SCHEDULE_STATE_INVALID`, `INVALID_SCHEDULE` (window entirely in the past) and `LINE_NOT_ACTIVE`,
    with an example of each;
  - `withdrawSchedule`: a draft is discarded without an event, a repeat answers `200`, and the overridden trips
    are reinstated and recomputed;
  - `createSchedule`: `422` for `INVALID_SCHEDULE` and `LINE_NOT_ACTIVE`;
  - `overrideTripCapacity`: add the `TripStateInvalid` response (`TRIP_STATE_INVALID`: withdrawn, cancelled or
    started), with `200` and no event on the same capacity.

  Set `x-implemented: true` on the six FEAT-CORE-04 operations. Add
  `test_fr_net_04_schedule_operations_implemented_and_declare_errors` (all six implemented and staff-only, with
  `401`, `403` and the codes above), and verify `tests/test_contracts.py` and
  `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases` pass.
  (Refs: FR-NET-04, FR-OCC-01, NFR-SEC-01, TD-006, TD-009, TD-012)
- [x] 1.3 Drop `outdated` from `contracts/schemas/schedule-summary-v1.schema.json`: from `required`, from
  `properties` and from the example. Drop it also from the examples of `core.schedule.published-v1` and
  `core.schedule.withdrawn-v1`, keeping `event_version` 1. Add a second example with the same `trip_id` and a
  later `updated_at` to `core.trip.scheduled-v1`, for the recomputed trip. Add
  `test_fr_net_06_schedule_summary_has_no_outdated_flag`, and verify `tests/test_contracts.py` passes, including
  every event example. (Refs: FR-NET-06, NFR-COM-03, TD-008, TD-012)

  Superseded by 1.4: #102's gate refuses a removed field under `event_version` 1, so the v1 files are back to
  their `main` content, and the summary without `outdated` and the schedule events at `event_version` 2 are the v2
  files. `test_fr_net_06_schedule_summary_has_no_outdated_flag` checks v2.
- [x] 1.4 Move the summary change to `event_version` 2, after merging #93 with #102's gate: restore
  `contracts/schemas/schedule-summary-v1.schema.json` and the v1 `core.schedule.published` and
  `core.schedule.withdrawn` event schemas to their `main` content; add `schemas/schedule-summary-v2.schema.json`
  without `outdated`, and `events/core.schedule.{published,withdrawn}-v2.schema.json` referencing it, with the
  `x-consumers` and `x-queues` of v1 and one example each; point the schedule responses of `core-v1.yaml` at
  `schedule-summary-v2`; list the v2 files in `contracts/README.md`. Point
  `test_fr_net_06_schedule_summary_has_no_outdated_flag` at the v2 schemas, and verify
  `python -m pytest tests/test_contracts.py` passes, including `test_nfr_com_08_event_compatibility_gate`.
  (Refs: FR-NET-06, NFR-COM-08, TD-012)

## 2. Database and test data

- [x] 2.1 Add `core/migrations/009_schedule_departures.sql`:
  - `schedule_trips.departure_minutes INTEGER NOT NULL`, with
    `CONSTRAINT schedule_trips_departure_minutes_check CHECK (departure_minutes BETWEEN 0 AND 1439)`;
  - a comment stating that `scheduled_at` is fixed once a trip has started, and that `schedule_stops`,
    `schedule_trip_stop_times` and `schedules.outdated` are retired.

  Add `009_schedule_departures.rollback.sql`, which raises an exception and changes nothing while
  `schedule_trips` has rows, and otherwise drops the check and the column. Verify
  `test_fr_net_05_template_trip_departure_rules_in_database` (`NULL`, `-1` and `1440` rejected; `0` and `1439`
  accepted), `test_fr_net_05_migration_009_rollback_reapplies_without_template_trips`,
  `test_fr_net_05_migration_009_rollback_refused_with_template_trips` and the existing
  `test_nfr_dep_08_core_migrations_roll_back_cleanly` pass with `make test-integration`.
  (Refs: FR-NET-05, NFR-ARC-04, NFR-DEP-08, TD-001)
- [x] 2.2 Update `testsupport/core_seed.py`:
  - `insert_schedule_trip` takes `departure` and writes `departure_minutes`, and no longer writes
    `schedule_trip_stop_times`;
  - `insert_schedule` drops `copy_stops`;
  - `seed_trip` derives the departure from its first stop time.

  Verify `make test-integration` passes for core and for ticketing's `test_core_trip_contract.py`, and that
  `grep -rn "schedule_stops\|schedule_trip_stop_times\|outdated" core testsupport` finds only migrations `005`,
  `009` and their rollbacks. (Refs: NFR-TST-02, TD-001)

## 3. Stop times and the trip planner

- [x] 3.1 Add `core/trips/timing.py` with the pure `stop_times(service_day, departure_minutes, line_stops)`. It
  places the times in `Europe/Lisbon`: the first occurrence of a repeated time, and the change instant for a time
  that does not exist. `expected_at` equals `scheduled_at`, and it asserts that `scheduled_at` never decreases.
  Verify the unit tests pass:
  - `test_fr_net_03_stop_time_is_departure_plus_travel_time`;
  - `test_nfr_dat_03_trip_past_midnight_stop_times` (`2026-12-18`, `23:30`, `0, 40, 75`);
  - `test_nfr_dat_03_spring_forward_gap_maps_to_change_instant` (`2027-03-28`, `00:30`, `0, 45, 120`);
  - `test_nfr_dat_03_fall_back_takes_first_occurrence` (`2026-10-25`, `00:50`, `0, 40, 80`);
  - `test_nfr_dat_03_latest_stop_time_is_47_59` (`23:59` with `1440`).

  (Refs: FR-NET-03, NFR-DAT-03, TD-002)
- [x] 3.2 Add `core/schedules/` (`model.py`, `repository.py`, `planner.py`), following `core/network/`.
  `TripPlanner` provides:
  - `generate(schedule, from_day, to_day)` for the days the schedule wins, skipping runs whose first stop is at
    or before `now`;
  - `reconcile(line_id, days)` with the winner per day and the transitions of TD-005, leaving cancelled trips
    alone and never generating or reinstating on a deactivated line;
  - `recompute_line(line_id)` for `scheduled` trips whose first stop's `expected_at` is after `now`.

  Recompute and reinstatement replace `trip_stop_times` and keep the `trips` row and its capacity. Only trips
  whose stop times changed get `updated_at = now` and their event: `core.trip.scheduled`, `.withdrawn` or
  `.reinstated`, with the `snapshot` of `core/trips/service.py`. Verify the unit tests pass:
  - `test_fr_net_04_highest_priority_schedule_wins_each_day`;
  - `test_fr_net_04_departed_runs_and_past_days_not_generated`;
  - `test_fr_net_04_cancelled_trips_untouched_by_reconcile`;
  - `test_fr_net_07_deactivated_line_reconcile_only_withdraws`;
  - `test_fr_net_07_recompute_skips_trips_with_unchanged_stop_times`.

  (Refs: FR-NET-03, FR-NET-04, FR-NET-06, FR-NET-07, TD-003, TD-004, TD-005, TD-008)

## 4. Schedules

- [x] 4.1 Add `core/schedules/service.py` and `api.py`, register them in `core/app.py`, and implement
  `createSchedule`:
  - trim the name, validate the shape in the handler (`400`);
  - check the window order and the 90-day limit (`422 INVALID_SCHEDULE`);
  - an unknown line answers `404 LINE_NOT_FOUND`, a deactivated one `422 LINE_NOT_ACTIVE`;
  - insert the draft and its template trips in one transaction, with no event.

  Verify the integration tests pass:
  - `test_fr_net_03_staff_create_draft_schedule`, whose body validates against `ScheduleDetail`;
  - `test_fr_net_03_duplicate_departures_accepted`;
  - `test_fr_net_05_malformed_schedule_rejected`;
  - `test_fr_net_04_invalid_schedule_window_rejected`;
  - `test_fr_net_03_unknown_or_deactivated_line_rejected`;
  - `test_nfr_sec_01_passenger_or_anonymous_cannot_create_schedule`;
  - `test_fr_net_03_database_down_create_schedule_unavailable`.

  (Refs: FR-NET-03, FR-NET-04, FR-NET-05, FR-OCC-01, NFR-SEC-01, TD-001, TD-006, TD-011)
- [x] 4.2 Implement `listSchedules` (optional `line_id`) and `getSchedule`, with template stop times computed by
  `stop_times` from the line's current `line_stops`. Verify the integration tests pass:
  - `test_fr_net_03_schedule_detail_shows_computed_stop_times`;
  - `test_fr_net_03_schedule_detail_follows_line_edit`;
  - `test_fr_net_04_staff_list_schedules_of_line`;
  - `test_fr_net_04_unknown_schedule_not_found`;
  - `test_nfr_sec_01_passenger_or_anonymous_cannot_read_schedules`.

  (Refs: FR-NET-03, FR-NET-04, NFR-SEC-01, TD-001, TD-002)
- [x] 4.3 Implement `publishSchedule`. In order:
  1. lock the line `FOR NO KEY UPDATE` and check it is active;
  2. lock the schedule `FOR UPDATE`;
  3. apply the lifecycle table of TD-006 and reject a window entirely before today in Lisbon;
  4. set `published` and map `23P01` to `409 SCHEDULE_CONFLICT`;
  5. write `core.schedule.published`;
  6. call `reconcile` from `max(valid_from, today)` to `valid_to`.

  Verify the integration tests pass:
  - `test_fr_net_03_publish_generates_trips_of_window` (19 trips at `2026-12-07T10:00:00Z`; one
    `core.schedule.published` event valid against its v2 schema and 19 `core.trip.scheduled` events valid
    against their v1 schema, with the request's correlation id);
  - `test_fr_net_04_publish_skips_days_before_today`;
  - `test_fr_net_04_publish_window_in_past_rejected`;
  - `test_nfr_dat_03_publish_generates_across_spring_forward`;
  - `test_fr_net_04_repeated_publication_writes_nothing`;
  - `test_fr_net_04_publish_withdrawn_schedule_rejected`;
  - `test_fr_net_04_publish_on_deactivated_line_rejected`;
  - `test_fr_net_05_same_priority_shared_day_conflict`;
  - `test_nfr_rel_02_outbox_failure_publish_leaves_draft`;
  - `test_nfr_rel_02_broker_down_publish_succeeds`;
  - `test_nfr_sec_01_passenger_or_anonymous_cannot_publish_schedule`.

  (Refs: FR-NET-03, FR-NET-04, FR-NET-05, FR-NET-06, FR-OCC-01, NFR-DAT-03, NFR-REL-02, NFR-COM-06, TD-004,
  TD-005, TD-006, TD-007, TD-008)

  8.2 moves the active-line check after the lifecycle table, and 8.1 adds the trip locks.
- [x] 4.4 Implement `withdrawSchedule` with the same locks:
  - a draft becomes `withdrawn` with no event;
  - a published schedule becomes `withdrawn`, writes `core.schedule.withdrawn` and calls `reconcile` over its
    remaining window;
  - a repeat answers `200` with no event.

  Verify the integration tests pass:
  - `test_fr_net_04_withdraw_published_keeps_started_and_past_trips`;
  - `test_fr_net_04_withdraw_draft_discards_without_event`;
  - `test_fr_net_04_repeated_withdrawal_writes_nothing`;
  - `test_fr_net_04_withdraw_unknown_schedule_not_found`;
  - `test_fr_net_04_holiday_override_withdraws_base_trips_of_day`;
  - `test_fr_net_04_stacked_overrides_reinstate_next_priority`, with the event counts of the "Override reinstates
    trips" scenario;
  - `test_fr_net_04_override_keeps_started_base_trip`;
  - `test_fr_net_07_reinstated_trip_follows_current_line`;
  - `test_nfr_sec_01_passenger_or_anonymous_cannot_withdraw_schedule`.

  (Refs: FR-NET-04, FR-NET-06, FR-NET-07, NFR-COM-06, NFR-SEC-01, TD-003, TD-005, TD-006, TD-008)
- [x] 4.5 Add the race test for TD-007, with two connections ordered by a barrier:
  `test_fr_net_04_concurrent_stacked_publications_one_winner_per_day`. Both publications answer `200`, and every
  shared day afterwards has `scheduled` trips of the higher priority only, in both orders. Verify it passes.
  (Refs: FR-NET-04, NFR-REL-03, TD-007)
- [x] 4.6 Add a README section on schedules for staff:
  - the five schedule endpoints and departures from `00:00` to `23:59`;
  - stop times computed from the line's travel times;
  - priorities and stacked overrides;
  - generation from today at publication, and a discarded draft;
  - `SCHEDULE_CONFLICT`, `SCHEDULE_STATE_INVALID`, `INVALID_SCHEDULE` and `LINE_NOT_ACTIVE`.

  Replace the sentence in the network section that says line edits reach trips only once schedules exist. Verify
  each documented request runs as written against `make compose-up` with a staff token from
  `core.accounts.bootstrap_staff`. (Refs: FR-NET-03, FR-NET-04, NFR-MNT-03, TD-005, TD-006)

- [x] 4.7 Write the schedule events with `event_version` 2 (TD-012): pass `event_version=2` from the schedule
  service. Assert `event_version` 2, and validity against the v2 schema, in
  `test_fr_net_03_publish_generates_trips_of_window` and
  `test_fr_net_04_withdraw_published_keeps_started_and_past_trips`. Verify with `make test` and
  `make test-integration`. (Refs: FR-NET-06, NFR-COM-08, TD-012)

## 5. Line edits

- [x] 5.1 Give `NetworkService` a `TripRecompute` protocol, wired to `TripPlanner` in `core/network/api.py`, and
  call `recompute_line` in `update_line` after `replace_line_stops`, when the stops or travel times changed.
  Remove the FEAT-CORE-04 comment there. Verify unit `test_fr_net_07_rename_does_not_recompute` (fake planner) and
  these integration tests pass:
  - `test_fr_net_07_line_edit_recomputes_unstarted_trips` (same `trip_id` and capacity; the running trip
    unchanged);
  - `test_fr_net_07_recompute_keeps_overridden_capacity`;
  - `test_fr_net_07_line_edit_one_line_event_and_trip_scheduled_per_trip`;
  - `test_nfr_dat_03_recompute_across_spring_forward`;
  - `test_fr_net_07_delayed_first_stop_counts_as_not_started`, with `expected_at` set directly;
  - `test_fr_net_07_withdrawn_and_cancelled_trips_not_recomputed`;
  - `test_nfr_rel_02_recompute_failure_rolls_back_line_and_trips`.

  (Refs: FR-NET-03, FR-NET-06, FR-NET-07, NFR-DAT-03, NFR-REL-02, TD-003, TD-004, TD-008)
- [x] 5.2 Add the platform-foundation acceptance tests in `core/tests/integration/test_trip_endpoints.py`:
  - `test_fr_net_07_started_trip_keeps_scheduled_times_after_line_edit`;
  - `test_fr_his_01_past_trip_reads_as_it_ran_after_line_edit`;
  - `test_fr_net_07_unstarted_trip_recomputed_keeps_identity`.

  Add the race test `test_fr_net_07_line_edit_races_publication_trips_match_line`: both answer `200`, and every
  unstarted trip matches the committed travel times, in both orders. Verify all four pass.
  (Refs: FR-NET-07, NFR-DAT-03, FR-HIS-01, NFR-REL-03, TD-004, TD-007)
- [x] 5.3 Extend the README sections: the network section states that a change of stops or travel times
  recomputes every trip not yet started, and the schedule section states that started trips keep their times.
  Verify the documented line update runs as written and that the trips it changes are visible through
  `GET /api/v1/trips`. (Refs: FR-NET-07, NFR-MNT-03, TD-003)

## 6. Trip capacity

- [x] 6.1 Implement `overrideTripCapacity` in `core/trips/`:
  1. staff only;
  2. lock the trip `FOR UPDATE`;
  3. `404 TRIP_NOT_FOUND`;
  4. `422 TRIP_STATE_INVALID` unless the trip is `scheduled` and its first stop's `expected_at` is after `now`;
  5. `200` with no event when the capacity is the same;
  6. otherwise set the capacity, set `updated_at = now` and write `core.trip.updated`.

  Verify the integration tests pass:
  - `test_fr_occ_01_staff_override_trip_capacity` (the snapshot and the event validate; the template trip and
    the other trips are unchanged);
  - `test_fr_occ_01_same_capacity_writes_no_event`;
  - `test_fr_occ_01_withdrawn_cancelled_or_started_trip_rejected`;
  - `test_fr_occ_01_invalid_capacity_rejected`;
  - `test_nfr_sec_01_passenger_or_anonymous_cannot_override_capacity`.

  Add the capacity override to the README schedule section. (Refs: FR-OCC-01, FR-NET-06, NFR-SEC-01,
  NFR-COM-06, TD-004, TD-009)

## 7. Integration and review

- [x] 7.1 Run `make lint`, `make test`, `make test-integration` and
  `openspec validate add-schedules-and-trips --strict`, and verify they all exit 0. Record in `review.md` the time
  a 90-day publication of 60 trips a day takes in the integration database, for TD-010.
  (Refs: NFR-TST-01, NFR-TST-02, NFR-TST-05, TD-010)
- [x] 7.2 Write `review.md` in this change folder, with Claim, Command, Exit code and Verdict (PASS or DEFERRED)
  for each requirement and task. Expected DEFERRED claims, each with its follow-up:
  - publishing schedule and trip events from the outbox (FEAT-CORE-07 relay);
  - disruption effects in generation, recompute and reinstatement (FEAT-CORE-06, #53);
  - the rolling generation job and its ADR (TD-010, linked to #51 and #54);
  - staff schedule screens (FEAT-WEB-06, #61);
  - the timetable built on the new `TemplateTrip` (FEAT-CORE-05, #52);
  - dropping `schedule_stops`, `schedule_trip_stop_times` and `schedules.outdated` in a later release.

  (Refs: NFR-MNT-01, NFR-TST-09)

## 8. Review follow-ups (PR #98)

- [x] 8.1 Lock the trips that reconcile and recompute read (TD-007):
  - `trips_on_days` and `unstarted_trips` select `FOR UPDATE OF trips`, after the line lock;
  - a recompute locks every trip of the line from today, then reads `now`, then picks those not yet
    started; the schedule and network services read `now` after the trip locks;
  - each trip event is built from the locked row.

  Add the race tests, with two connections ordered by a barrier, in both orders:
  - `test_nfr_rel_03_capacity_override_races_line_edit`: both answer `200`; the trip has the new capacity and
    the new stop times; the trip event with the later `occurred_at` carries both;
  - `test_nfr_rel_03_capacity_override_races_override_publication`: either the override answers
    `422 TRIP_STATE_INVALID`, or both answer `200` and `core.trip.withdrawn` carries the new capacity.

  Mutation check: without the trip lock, `test_nfr_rel_03_capacity_override_races_line_edit` fails. Verify with
  `make test` and `make test-integration`. (Refs: FR-OCC-01, FR-NET-07, NFR-REL-03, TD-007)
- [x] 8.2 Apply the lifecycle table of TD-006 before the publish checks: a published schedule answers `200` and a
  withdrawn one `422 SCHEDULE_STATE_INVALID` before the line is checked. Add
  `test_fr_net_04_repeated_publication_on_deactivated_line_answers_200` (same `updated_at`, no trip, no event), and
  verify it and `test_fr_net_04_publish_on_deactivated_line_rejected` pass. (Refs: FR-NET-04, NFR-COM-06, TD-006)
- [x] 8.3 Update `review.md`:
  - mark row 1.3 superseded by 1.4, and correct row 4.3 to the v2 schema of `core.schedule.published`;
  - re-run the commands of 7.1 at the final head and record their counts in row 7.1;
  - add rows for 8.1 and 8.2, and the new race tests to the NFR-REL-03 requirement row;
  - update the precondition's deferred claim with the archive plan; the archive commits close it.

  (Refs: NFR-MNT-01, NFR-TST-09)

## Workflow follow-up

- Inform the owners in the pull request; interface changes need their approval:
  - notification: the Schedule summary drops `outdated`, and the schedule events move to `event_version` 2,
    which notification must accept before the relay (FEAT-CORE-07) publishes them;
  - web: `ScheduleInput` takes `{departure, capacity}`, `TemplateTrip` computes its stop times with `stop_id`, and
    `TRIP_STATE_INVALID` and `LINE_NOT_ACTIVE` are new on the schedule and capacity operations;
  - ticketing: `core.trip.scheduled` repeats for a recomputed trip with the same `trip_id`, and
    `testsupport/core_seed.py` changed.
- Open the follow-up issue for the rolling generation job (TD-010), linked to #51 and #54, with the ADR as part of
  it.
- Note on #53 that the disruption effects are added after `stop_times` in `TripPlanner`, so that generation,
  recompute and reinstatement apply them, and that cancelled trips are reinstated through the same recompute.
  FEAT-CORE-06 must make a recompute re-apply open delays from the disruption record: today it sets `expected_at`
  to the new `scheduled_at`, which would erase a delay once delays can be registered.
- Note on #52 that `Timetable.trips` uses the new `TemplateTrip`, and that its stop times come from the shared
  `stop_times` function.
- Update the pull request description: it targets `main` and is no longer stacked on #93; the Schedule summary
  and the schedule events are at v2 (Changes 6, and Impact for notification); the test counts of the final 7.1 run
  (Validation); the 1.4 and 8.x rework under "Validation failures and rework".
- Archive `add-network-management` in this pull request as its own commit, then archive this change as the last
  commit, both after a human asks.
