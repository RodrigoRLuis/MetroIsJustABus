# Tasks

Test names below are the names the acceptance and failure tests carry. They live in these files:

- unit tests of the effects function and scope validation: new `core/tests/test_disruption_effects.py` and
  `core/tests/test_disruption_service.py` (fake stores);
- unit tests of the planner with effects: the existing `core/tests/test_schedule_service.py`;
- unit tests of the handlers without a database: new `core/tests/test_disruption_api.py`;
- endpoint tests against real PostgreSQL: new `core/tests/integration/test_disruption_endpoints.py`, and the
  existing `test_schedule_endpoints.py` and `test_network_endpoints.py` for the planner and stop paths;
- contract tests: `tests/test_contracts.py`.

Tests inject the clock (`testsupport/clock.py`), and none sleeps or reads the real clock. Every response in the
endpoint tests is validated against `core-v1.yaml` with `testsupport.contracts.validate_response`, and every outbox
row against its event schema. Unit tests run with `make test`, endpoint tests with `make test-integration`.

## 1. Base branch

- [x] 1.1 Refresh the stack: merge the latest `origin/feat/add-network-management` into
  `feat/add-schedules-and-trips`, that into `feat/add-passenger-consultation`, and that into this branch, resolving
  conflicts on each branch. Verify `limit_lock_wait`, `lock_wait_is_conflict` and `share_lock_stops` exist in
  `core/network/repository.py`, and `make test` and `make test-integration` pass on this branch before any change.
  (Refs: NFR-COM-06, TD-008)

## 2. Contract and migration

- [x] 2.1 In `contracts/openapi/core-v1.yaml`, on the five FEAT-CORE-06 operations: set `x-implemented: true`; add
  the optional `Idempotency-Key` header and a `409 IDEMPOTENCY_CONFLICT` response to `registerDisruption`; add
  `409 CONCURRENT_CHANGE` to register, update, resolve and withdraw; add `422 INVALID_DISRUPTION_SCOPE` to update;
  state TD-002 to TD-004 in the descriptions. Change no schema. Add
  `test_fr_dis_01_disruption_operations_staff_and_implemented`, checking for each operation: `x-implemented` true,
  `security` requires `staff`, and the declared `401`, `403`, `404`, `409`, `422` and `503` codes. Verify
  `python -m pytest tests/test_contracts.py` passes, including the event compatibility gate.
  (Refs: FR-DIS-01, FR-DIS-02, NFR-SEC-01, NFR-COM-06, TD-010)
- [x] 2.2 Add `core/migrations/010_disruption_registration.sql` and its rollback: `idempotency_key` and
  `request_hash` nullable on `disruptions`, a check that both are set or both null, and a unique constraint on
  `idempotency_key`; `trips_named BOOLEAN NOT NULL DEFAULT false` with a check that it is true for delays and false
  for diversions. Extend `core/tests/integration/test_core_schema.py` with
  `test_nfr_com_06_disruption_idempotency_key_unique` (a second row with the same key is refused by the database),
  `test_fr_dis_04_trips_named_fits_type` and a rollback check. Verify with `make test-integration`.
  (Refs: NFR-COM-06, NFR-REL-01, FR-DIS-04, TD-009, TD-011)

## 3. Effects function

- [x] 3.1 Add `core/disruptions/effects.py` with `apply(trip, planned, stored, disruptions, now)` and the effective
  window of TD-002, reusing the window definition of the read side. Unit tests in
  `core/tests/test_disruption_effects.py`:
  - `test_fr_dis_04_line_cancellation_cancels_departures_inside_window` (the 13:40, 14:20, 15:50, 16:05 example);
  - `test_fr_dis_04_named_trip_cancelled_while_running`;
  - `test_fr_dis_04_cancellation_reaches_trip_past_midnight` (service day `2026-12-18`, `24:35`);
  - `test_fr_dis_03_delay_shifts_from_sequence` and `test_fr_dis_03_delay_ignores_window_start`;
  - `test_fr_dis_03_delay_across_clocks_going_back` (`2026-10-25`);
  - `test_fr_dis_05_diversion_marks_stops_inside_window_only` and
    `test_fr_dis_05_diversion_without_alternative`;
  - `test_fr_dis_07_delay_does_not_move_trip_into_cancellation`;
  - `test_fr_dis_02_resolution_ends_effect_on_later_stops` and `test_fr_dis_02_withdrawal_reverts_unpassed_stops`;
  - `test_fr_his_01_passed_stops_and_finished_trips_frozen`.

  Verify with `make test`. (Refs: FR-DIS-02, FR-DIS-03, FR-DIS-04, FR-DIS-05, FR-DIS-07, FR-HIS-01, NFR-DAT-03,
  TD-001, TD-002, TD-003)
- [x] 3.2 Add the combination rules of TD-004 to `apply`. Unit tests: `test_fr_dis_03_delays_add_by_sequence`,
  `test_fr_dis_05_latest_diversion_wins_then_earlier_returns`,
  `test_fr_dis_04_withdrawn_cancellation_keeps_delay`, and `test_fr_dis_03_result_independent_of_order` (the same
  disruptions in every order give the same result). Verify with `make test`.
  (Refs: FR-DIS-03, FR-DIS-04, FR-DIS-05, TD-004)

## 4. Planner applies effects

- [x] 4.1 In `core/schedules/`, add the `DisruptionReader` store method (TD-005), apply `effects.apply` after
  `stop_times()` in generation, reinstatement and recompute, write `not_served` and `alternative_stop_id` with stop
  times, link newly covered trips in `disruption_trips` (TD-006), and keep `core.trip.scheduled` with the effects in
  the snapshot (TD-007). Unit tests in `core/tests/test_schedule_service.py`:
  `test_fr_dis_04_generated_trip_inside_cancellation_is_cancelled`,
  `test_fr_dis_05_generated_trip_inside_diversion_not_served`,
  `test_fr_dis_05_reinstated_trip_gets_diversion`, `test_fr_dis_03_delay_survives_line_edit`. Integration tests in
  `test_schedule_endpoints.py`: `test_fr_dis_06_trip_generated_cancelled_writes_scheduled_snapshot` and
  `test_fr_dis_04_publication_waits_for_registration_on_same_line` (TD-008 race). Verify with `make test` and
  `make test-integration`, with every existing planner test still passing.
  (Refs: FR-DIS-03, FR-DIS-04, FR-DIS-05, FR-DIS-06, FR-NET-03, FR-NET-07, TD-005, TD-006, TD-007, TD-008)
- [x] 4.2 Add `TripPlanner.rebuild(trip_ids, cause_disruption_id, now, correlation_id)`: recompute each trip under
  TD-003 (fresh plan for a trip that is reinstated before it starts), write the changed ones, and choose each event
  by TD-007. Unit tests: `test_fr_dis_06_trip_event_type_by_change` (one case per table row, including delay and
  diversion removal), `test_fr_dis_06_unchanged_trip_writes_no_event`,
  `test_fr_dis_02_reinstated_trip_follows_current_line`,
  `test_fr_dis_02_lifted_cancellation_withdraws_trip_of_losing_schedule` (an override published meanwhile, and a
  deactivated line). Verify with `make test`.
  (Refs: FR-DIS-02, FR-DIS-06, FR-NET-06, TD-003, TD-005, TD-007)

## 5. Registration and preview

- [x] 5.1 Add scope validation and matching to `core/disruptions/service.py` (one function shared by register and
  preview), with the repository reads it needs. Unit tests in `core/tests/test_disruption_service.py`, one per
  rejected scope: `test_fr_dis_01_delay_names_one_trip`, `test_fr_dis_01_delay_sequence_within_trip`,
  `test_fr_dis_01_cancellation_lines_or_trips_not_both`, `test_fr_dis_01_diverted_stop_on_named_line`,
  `test_fr_dis_01_inactive_line_rejected`, `test_fr_dis_01_finished_or_withdrawn_trip_rejected`,
  `test_fr_dis_01_window_ends_after_start`. Verify with `make test`. (Refs: FR-DIS-01, FR-DIS-03, FR-DIS-04,
  FR-DIS-05, TD-006)
- [x] 5.2 Implement `registerDisruption` and `previewDisruption`: staff handlers in `core/disruptions/api.py`, the
  repository writes (disruption row, join tables), the locks of TD-008 with `limit_lock_wait()`, the
  `Idempotency-Key` flow of TD-009, `planner.rebuild`, and the `core.disruption.registered` event. Handler unit
  tests in `core/tests/test_disruption_api.py` for `400`, `401` and `403`. Endpoint tests:
  - `test_fr_dis_01_register_planned_diversion` (201, expanded ids, status `planned`);
  - `test_fr_dis_01_preview_writes_nothing` (same ids as a later registration; no row, trip change or event);
  - `test_fr_dis_06_registration_writes_disruption_and_trip_events` (4 `core.trip.cancelled` with
    `cause_disruption_id`, each valid against its schema);
  - `test_fr_inf_07_cancelled_trip_in_departures_and_trip_read`;
  - `test_nfr_com_06_retried_registration_returns_first_result`, `test_nfr_com_06_key_reused_for_other_body_409`,
    `test_nfr_com_06_concurrent_same_key_one_disruption`;
  - `test_fr_dis_05_deactivated_alternative_stop_rejected`, `test_fr_dis_05_diversion_races_stop_deactivation`;
  - `test_nfr_com_06_concurrent_delays_add_or_conflict`, `test_nfr_com_06_lock_wait_answers_409`;
  - `test_nfr_rel_02_outbox_failure_stores_nothing` (503) and `test_nfr_rel_02_broker_down_registration_succeeds`.

  Verify with `make test` and `make test-integration`. (Refs: FR-DIS-01, FR-DIS-04, FR-DIS-05, FR-DIS-06,
  FR-INF-07, NFR-SEC-01, NFR-COM-06, NFR-REL-01, NFR-REL-02, TD-006, TD-008, TD-009)
- [x] 5.3 Measure a registration at nominal volume: one line with 90 days of trips, an open-ended line cancellation.
  Add `test_fr_dis_04_long_cancellation_within_statement_timeout` to `test_disruption_endpoints.py`, using the
  existing nominal-volume generator, and record the measured time in `review.md`. Verify with
  `make test-integration`. (Refs: FR-DIS-04, NFR-PRF-01, TD-005)

## 6. Update, resolve and withdraw

- [x] 6.1 Implement `updateDisruption`: lock order of TD-008, re-matching when `ends_at` moves (TD-006),
  `planner.rebuild`, and `core.disruption.updated` only when something changed. Endpoint tests:
  `test_fr_dis_02_delay_update_replaces_minutes`, `test_fr_dis_02_shortened_cancellation_reinstates_trips`,
  `test_fr_dis_02_description_only_writes_one_event`, `test_fr_dis_02_delay_minutes_on_cancellation_422`,
  `test_fr_dis_02_update_closed_disruption_422`, `test_fr_dis_02_update_unknown_404`,
  `test_nfr_sec_01_passenger_cannot_update_disruption`. Verify with `make test-integration`.
  (Refs: FR-DIS-02, FR-DIS-03, NFR-SEC-01, TD-006, TD-007, TD-008)
- [x] 6.2 Implement `resolveDisruption` and `withdrawDisruption` with their events. Endpoint tests:
  `test_fr_dis_02_resolve_delay_restores_later_stops`, `test_fr_his_01_resolved_disruption_is_timetable_notice`,
  `test_fr_his_01_resolve_after_trips_ran_changes_nothing`, `test_fr_dis_02_withdraw_cancellation_follows_current_line`,
  `test_fr_dis_06_withdrawn_delay_writes_delayed_snapshot`, `test_fr_dis_02_repeated_resolution_or_withdrawal_422`,
  `test_fr_dis_02_resolve_or_withdraw_unknown_404`, `test_nfr_sec_01_passenger_cannot_resolve_or_withdraw`. Verify
  with `make test-integration`. (Refs: FR-DIS-02, FR-DIS-04, FR-DIS-06, FR-HIS-01, NFR-SEC-01, TD-003, TD-007)

## 7. Documentation and review

- [x] 7.1 Add a "Disruption management" section to `README.md`: the five operations, the matching rules, how to
  change a delay (update, do not register a second), how to change a scope (withdraw and register), the
  `Idempotency-Key`, and the `delay_from_sequence` caveat after a line edit. Update the `core/disruptions/__init__.py`
  docstring. Verify the documented `curl` example for a preview runs against the local compose stack.
  (Refs: FR-DIS-01, FR-DIS-02)
- [x] 7.2 Run the full suites and `openspec validate add-disruption-management --strict`. Verify `make test`,
  `make test-integration` and the validation all exit 0. (Refs: FR-DIS-01, FR-DIS-06)
- [x] 7.3 Write `review.md` in the change folder: one claim per spec requirement and per failure scenario, each with
  the command run, its exit code and a PASS or DEFERRED verdict, with reason and follow-up for any DEFERRED one.
  Record the follow-ups: diversion timing and departures at the alternative stop (#53), the staff disruption
  history read (FEAT-CORE-08), and staff screens (FEAT-WEB-06). (Refs: FR-DIS-01 to FR-DIS-07)

## 8. Staff list and read of disruptions

- [x] 8.1 In `contracts/openapi/core-v1.yaml`, add `get` to `/api/v1/admin/disruptions` (`listAdminDisruptions`) and
  to `/api/v1/admin/disruptions/{disruption_id}` (`getAdminDisruption`): `x-feature: FEAT-CORE-06`,
  `x-implemented: true`, `x-consumers: [web]`, `security: [{bearerAuth: [staff]}]`; query parameters `status` (enum
  `planned`, `active`, `resolved`, `withdrawn`), `line_id`, `stop_id`, `from` and `until` (date-time), `cursor` and
  `limit` (1 to 500, default 100) on the list; a `DisruptionPage` component (`items` of `disruption-v1`,
  `next_cursor`); descriptions stating the period rule (TD-013), the status derivation (TD-014), the line and stop
  matching and the order (TD-012); responses `200`, `400`, `401`, `403` and `503`, plus `404 DisruptionNotFound` on
  the single read. Change no file in `contracts/schemas/`. Add to `tests/test_contracts.py`
  `test_fr_dis_02_admin_disruption_reads_staff_only` (both operations: `x-implemented` true, `security` requires
  `staff`, the declared codes) and `test_fr_his_02_admin_disruption_list_filters_and_page` (the parameters, the
  `status` enum equal to the `status` enum of `disruption-v1`, `DisruptionPage` items referencing `disruption-v1`).
  Verify `python -m pytest tests/test_contracts.py` passes, including the event compatibility gate.
  (Refs: FR-DIS-02, FR-HIS-02, FR-ACC-04, NFR-SEC-01, TD-012, TD-015)
- [x] 8.2 In `core/disruptions/repository.py`, add the staff list query: the `status` predicate mirroring
  `derived_status` (TD-014), the `line_id` and `stop_id` predicate moved into one fragment shared with
  `LIST_DISRUPTIONS`, the period predicate of TD-013, and the keyset `(starts_at, id)` descending, reading `limit + 1`
  rows. Reuse `find` for the single read. Verify `make test` and `make test-integration` still pass, the public list
  tests included. (Refs: FR-DIS-02, FR-HIS-02, NFR-DAT-03, TD-012, TD-013, TD-014)
- [x] 8.3 In `core/disruptions/service.py`, add `list_for_staff(filters, after, limit)` and
  `get_for_staff(disruption_id)`: `now` from the injected clock, each item's status from `derived_status`, the next
  position from the last item only when more rows exist, `DISRUPTION_NOT_FOUND` when the id is unknown. Unit tests in
  `core/tests/test_disruption_service.py` with a fake store: `test_fr_dis_02_staff_list_status_from_derived_status`,
  `test_fr_dis_02_staff_list_next_cursor_only_when_more`, `test_fr_dis_02_staff_read_unknown_not_found`. Verify
  with `make test`. (Refs: FR-DIS-02, FR-HIS-02, TD-012, TD-014)
- [x] 8.4 In `core/disruptions/api.py`, add the two staff handlers: role `staff` checked before parsing; filters
  parsed with the parsers of `core/trips/api.py`; `status` one of the four; `from` before `until`; the cursor format
  of `core/trips/api.py` shared, holding `starts_at` and `disruption_id`. Handler unit tests in
  `core/tests/test_disruption_api.py`, without a database: `test_nfr_sec_01_anonymous_cannot_list_disruptions` (401),
  `test_fr_acc_04_passenger_cannot_list_or_read_disruptions` (403),
  `test_fr_his_02_reversed_or_empty_period_400`, `test_fr_dis_02_malformed_staff_list_filter_400` (unknown status,
  malformed id, instant without time zone, foreign cursor, `limit` 0 and 501). Verify with `make test`.
  (Refs: FR-DIS-02, FR-HIS-02, FR-ACC-04, NFR-SEC-01, TD-012, TD-015)
- [x] 8.5 Endpoint tests in `core/tests/integration/test_disruption_endpoints.py`, every response validated against
  `core-v1.yaml`:
  - `test_fr_dis_02_staff_list_every_status` and `test_fr_dis_02_staff_list_status_filter` (including a window
    ended without staff action, listed as `resolved`, and the TD-014 boundary instants);
  - `test_fr_dis_02_period_excludes_resolved_early_open_ended`, `test_fr_dis_02_withdrawn_listed_until_withdrawal`,
    `test_fr_dis_02_withdrawn_before_start_listed_at_start`, `test_fr_dis_02_period_bounds_half_open`;
  - `test_fr_dis_02_staff_list_line_filter`, `test_fr_dis_02_staff_list_stop_filter`;
  - `test_fr_dis_02_pages_stable_while_disruptions_change`;
  - `test_fr_dis_02_period_on_clocks_going_back` (`2026-10-25`) and
    `test_fr_dis_02_disruption_crossing_midnight_in_both_days`;
  - `test_fr_dis_02_staff_list_passenger_403_anonymous_401`, `test_fr_dis_02_staff_list_reversed_period_400`,
    `test_fr_dis_02_staff_list_database_down_503`;
  - `test_fr_dis_02_staff_read_withdrawn_disruption`, `test_fr_dis_02_staff_read_unknown_404`,
    `test_fr_dis_02_staff_read_malformed_id_400`, `test_fr_dis_02_staff_read_passenger_403_anonymous_401`.

  Verify with `make test-integration`. (Refs: FR-DIS-02, FR-HIS-02, FR-ACC-04, NFR-SEC-01, NFR-DAT-03, TD-012,
  TD-013, TD-014, TD-015)
- [x] 8.6 Add the two reads to the "Disruption management" section of `README.md` (filters, the period rule, the
  order, the cursor) and to the `core/disruptions/__init__.py` docstring. Verify the documented `curl` example for
  the list runs against the local compose stack. (Refs: FR-DIS-02, FR-HIS-02, TD-013)
- [x] 8.7 Run `make test`, `make test-integration` and `openspec validate add-disruption-management --strict`, and
  verify all exit 0. Append to `review.md` one claim per new spec requirement and per scenario, each with the command
  run, its exit code and a PASS or DEFERRED verdict, with reason and follow-up for any DEFERRED one. Replace the
  FEAT-CORE-08 follow-up recorded by 7.3: the staff disruption history read is delivered here; FEAT-CORE-08 keeps who
  registered or changed a disruption (FR-HIS-03) and the other resources' reads. (Refs: FR-DIS-02, FR-HIS-02,
  FR-ACC-04)

## Workflow follow-up

- Open the PR stacked on #105 and say so in its body. Rebase as #93, #98 and #105 merge. Done: all three are merged,
  and the branch merges `main` after them.
- Archive as the last commit of the PR, after #93 and #98 are archived, so the `network-management` main spec exists
  for the MODIFIED delta. Both are archived on `main`.
