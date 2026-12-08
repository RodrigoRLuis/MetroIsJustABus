# Tasks

Test names below are the names the acceptance and failure tests carry. Unit tests of the network service live in
`core/tests/test_network_service.py`, endpoint tests against real PostgreSQL in
`core/tests/integration/test_network_endpoints.py`, database rule tests in
`core/tests/integration/test_core_schema.py`, contract tests in `tests/test_contracts.py`. Tests inject the clock;
none sleeps or reads the real clock. Concurrency tests reuse the `in_parallel` helper pattern of
`core/tests/integration/test_accounts.py`.

## 1. Contracts

- [x] 1.1 Make stop coordinates required: in `contracts/schemas/stop-v1.schema.json` drop `null` from `latitude` and
  `longitude`; in `contracts/openapi/core-v1.yaml` add both to `StopInput.required` and drop `"null"` from their
  types in `StopInput` and `StopUpdate`. Add `test_fr_net_01_stop_contract_requires_coordinates` (a `StopInput`
  without `latitude` and one with `longitude: null` are rejected, the Stop schema rejects `null` coordinates), and
  verify `python -m pytest tests/test_contracts.py` passes, including the `core.stop.*` event examples.
  (Refs: FR-NET-01, FR-NET-05, NFR-COM-08, TD-006)
- [x] 1.2 In `core-v1.yaml`, add responses `LineInUse` (`LINE_IN_USE`) and `LineNotActive` (`LINE_NOT_ACTIVE`);
  give `deactivateLine` `422 LineInUse`; give `updateStop` `422 StopNotActive`; make `updateLine`'s `422`
  describe both `STOP_NOT_ACTIVE` and `LINE_NOT_ACTIVE` with an example of each; reword the `StopInUse`
  description and `deactivateStop` description to the TD-003 rule; describe on all three deactivations that a
  repeat answers `200` with the current state. Add `test_fr_net_02_line_operations_declare_in_use_and_not_active`
  and `test_fr_net_01_update_stop_declares_stop_not_active`, and verify `tests/test_contracts.py` passes.
  (Refs: FR-NET-01, FR-NET-02, FR-NET-05, TD-001, TD-002, TD-003)
- [x] 1.3 Add `listAdminStops` (`GET /api/v1/admin/stops`) and `listAdminLines` (`GET /api/v1/admin/lines`) with
  `bearerAuth: [staff]`, an optional `status` query parameter (`active`, `deactivated`), responses `200`
  (`StopList`, `LineList`), `400`, `401`, `403`, `503`, `x-feature: FEAT-CORE-03`; set `x-implemented: true` on
  these two and on `createStop`, `updateStop`, `deactivateStop`, `createLine`, `updateLine`, `deactivateLine`.
  Add `test_fr_net_01_admin_network_operations_implemented_and_staff_only` (all eight implemented, each declares
  `bearerAuth: [staff]`, `401` and `403`), and verify `tests/test_contracts.py` and
  `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases` pass. (Refs: FR-NET-01, FR-NET-02, NFR-SEC-01,
  TD-010)
- [x] 1.4 Give lines travel times in the contracts: in `core-v1.yaml` replace `stop_ids` in `LineInput` (required)
  and `LineUpdate` with `stops`, an array of at least two `{stop_id, travel_minutes}` objects
  (`additionalProperties: false`, both required, `travel_minutes` an integer with minimum 0, description of the
  first-is-0 and never-decreasing rule), update the `createLine` example, and drop the outdated-schedules sentence
  from `updateLine`; in `contracts/schemas/line-v1.schema.json` add required `travel_minutes` (integer, minimum 0)
  to the stop items, add it to the examples, and replace the description's sentence on schedules with a reference
  to TD-008 (the snapshot change moves to `line-v2` in 1.7). Add
  `test_fr_net_02_line_contract_takes_travel_times` (`LineInput` with `stop_ids`, a stop without
  `travel_minutes`, and `travel_minutes` `2.5` or `-1` are rejected; the Line schema requires `travel_minutes`),
  and verify `python -m pytest tests/test_contracts.py` passes, including the `core.line.*` event examples.
  (Refs: FR-NET-02, FR-NET-05, NFR-COM-08, TD-008)
- [x] 1.5 Bound travel times in the contracts: add `maximum: 1440` to `travel_minutes` in `core-v1.yaml` (the
  stops of `LineInput` and `LineUpdate`) and in `line-v1.schema.json`, with the bound and its reason in both
  descriptions. Extend `test_fr_net_02_line_contract_takes_travel_times` so that `1441` is rejected and `1440`
  accepted by `LineInput` and the Line schema, and verify `python -m pytest tests/test_contracts.py` passes.
  (Refs: FR-NET-02, FR-NET-05, NFR-COM-08, TD-008)
- [x] 1.6 Fix line codes and add the lock-wait conflict in `core-v1.yaml`: remove `code` from `LineUpdate`, from
  `updateLine`'s description and its `409 LineCodeTaken`; add a response `ConcurrentChange` (`409`,
  `CONCURRENT_CHANGE`) to `updateStop`, `deactivateStop`, `updateLine` and `deactivateLine`, and give `createLine`'s
  `409` named examples of `LINE_CODE_TAKEN` and `CONCURRENT_CHANGE`. Add
  `test_fr_net_07_line_update_contract_has_no_code` (`LineUpdate` with `code` is rejected) and
  `test_nfr_rel_03_locking_operations_declare_concurrent_change`, and verify
  `python -m pytest tests/test_contracts.py` passes. (Refs: FR-NET-02, FR-NET-07, NFR-REL-03, TD-011, TD-012)
- [x] 1.7 Move the snapshot changes to `event_version` 2, after merging `main` (#102): restore
  `contracts/schemas/stop-v1.schema.json`, `line-v1.schema.json` and the six v1 `core.stop.*` and `core.line.*`
  event schemas to their `main` content; add `schemas/stop-v2.schema.json` and `schemas/line-v2.schema.json` with the
  changes of 1.1, 1.4 and 1.5, and `events/core.stop.{created,updated,deactivated}-v2.schema.json` and
  `events/core.line.{created,updated,deactivated}-v2.schema.json` referencing them, with the `x-consumers` and
  `x-queues` of v1 and one example each; point the stop and line schemas of `core-v1.yaml` to the v2 data schemas;
  list the v2 files in the `contracts/README.md` layout table. Point `test_fr_net_01_stop_contract_requires_coordinates`
  and `test_fr_net_02_line_contract_takes_travel_times` at the v2 schemas, add
  `test_nfr_com_08_network_events_have_v2_schemas` (each of the six network event types has a v2 schema whose `data`
  references `stop-v2` or `line-v2`), and verify `python -m pytest tests/test_contracts.py` passes, including
  `test_nfr_com_08_event_compatibility_gate`. (Refs: FR-NET-01, FR-NET-02, FR-NET-06, NFR-COM-08, TD-013)

## 2. Database rules

- [x] 2.1 Add `core/migrations/008_network_rules.sql` and `008_network_rules.rollback.sql`: unique index
  `lines_code_lower_key ON lines (lower(code))`, CHECKs `code = btrim(code)` and `name = btrim(name)` on `lines`
  and `name = btrim(name)` on `stops`, `latitude` and `longitude` `NOT NULL`; the rollback drops exactly these.
  Update fixtures in `core/tests/integration/` that insert stops without coordinates. Verify
  `test_fr_net_05_line_code_unique_regardless_of_case_in_database`,
  `test_fr_net_05_untrimmed_names_and_codes_rejected_in_database`,
  `test_fr_net_05_stop_without_coordinates_rejected_in_database`,
  `test_fr_net_05_migration_008_rollback_keeps_valid_network` and the existing
  `test_nfr_dep_08_core_migrations_roll_back_cleanly` pass with `make test-integration`. (Refs: FR-NET-05,
  NFR-ARC-04, NFR-DEP-08, TD-005, TD-006)
- [x] 2.2 Extend `008_network_rules.sql` with `line_stops.travel_minutes INTEGER NOT NULL` and a named CHECK
  `line_stops_travel_minutes_check (travel_minutes >= 0)`, no default and no backfill. In
  `008_network_rules.rollback.sql`, first raise an exception while `line_stops` has rows, so the rollback changes
  nothing, and otherwise also drop the column. Give `insert_line` in `testsupport/core_seed.py` travel times.
  Verify `test_fr_net_05_line_stop_without_valid_travel_time_rejected_in_database` (`NULL` and `-1` rejected),
  `test_fr_net_05_migration_008_rollback_keeps_valid_network` (now on a database with stops and no line stops),
  `test_fr_net_05_migration_008_rollback_refused_while_lines_have_stops` (rollback exits non-zero, `008` stays
  applied, rows and travel times unchanged) and `test_nfr_dep_08_core_migrations_roll_back_cleanly` pass with
  `make test-integration`. (Refs: FR-NET-05, NFR-ARC-04, NFR-DEP-08, TD-008)
- [x] 2.3 In `008_network_rules.sql`, make `line_stops_travel_minutes_check` `CHECK (travel_minutes BETWEEN 0 AND
  1440)` under the same name, with the reason in its comment; `008_network_rules.rollback.sql` still drops it by
  name. Add `1441` (`CheckViolation`) to `test_fr_net_05_line_stop_without_valid_travel_time_rejected_in_database`
  and verify it, `test_fr_net_05_migration_008_rollback_keeps_valid_network`,
  `test_fr_net_05_migration_008_rollback_refused_while_lines_have_stops` and
  `test_nfr_dep_08_core_migrations_roll_back_cleanly` pass with `make test-integration`. (Refs: FR-NET-05,
  NFR-ARC-04, NFR-DEP-08, TD-008)

## 3. Stops

- [x] 3.1 Add `core/network/` (`model.py`, `repository.py`, `service.py`, `api.py`) following `core/accounts/`:
  thin handler with `require_auth("staff")` and full input validation, service with the injected clock and no
  SQL, repository with SQL only; register the blueprint in `core/app.py`. Implement `createStop` (trim name,
  write `core.stop.created` through `Outbox.append` in the same transaction, using
  `platform_common.events.event_envelope` with the request's correlation id). Verify unit
  `test_fr_net_01_create_stop_trims_name` and integration `test_fr_net_01_staff_create_stop` (body and event data
  validate against the Stop and `core.stop.created` v1 schemas),
  `test_fr_net_05_blank_name_or_missing_coordinates_rejected`,
  `test_nfr_sec_01_passenger_or_anonymous_cannot_create_stop`,
  `test_fr_net_01_database_down_create_stop_unavailable` and
  `test_nfr_rel_02_outbox_failure_rolls_back_stop_creation` pass. (Refs: FR-NET-01, FR-NET-05, FR-NET-06,
  NFR-SEC-01, NFR-REL-02, TD-006, TD-009)
- [x] 3.2 Implement `updateStop`: lock the stop `FOR UPDATE`, `404 STOP_NOT_FOUND`, `422 STOP_NOT_ACTIVE` for a
  deactivated stop, no-op returns the current snapshot with no event and unchanged `updated_at`, otherwise one
  `core.stop.updated` event. Verify unit `test_fr_net_06_stop_update_without_change_writes_no_event` and
  integration `test_fr_net_01_staff_rename_stop_trip_stop_times_unchanged`,
  `test_fr_net_01_update_deactivated_or_unknown_stop_rejected`, `test_fr_net_05_invalid_stop_update_rejected`
  and `test_nfr_sec_01_passenger_cannot_update_stop` pass. (Refs: FR-NET-01, FR-NET-05, FR-NET-06, FR-NET-07,
  NFR-SEC-01, TD-001, TD-009)
- [x] 3.3 Implement `deactivateStop`: lock the stop `FOR UPDATE`, then check "in use" per TD-003 against the
  injected `now` (active line sequence, `scheduled` trip stop times at or naming it as alternative with
  `expected_at >= now`, open diversions naming it as alternative), answer `422 STOP_IN_USE`, repeat returns the
  current snapshot without event, otherwise one `core.stop.deactivated` event. Verify unit
  `test_fr_net_01_repeated_stop_deactivation_writes_no_event` and integration
  `test_fr_net_01_deactivate_unused_stop`, `test_fr_net_05_stop_on_active_line_in_use`,
  `test_fr_net_05_stop_only_on_deactivated_line_can_be_deactivated`,
  `test_nfr_dat_03_trip_after_midnight_keeps_stop_in_use`,
  `test_nfr_dat_03_trip_after_dst_change_keeps_stop_in_use`,
  `test_fr_net_05_passed_cancelled_or_withdrawn_trips_do_not_keep_stop_in_use`,
  `test_fr_net_05_alternative_stop_of_open_diversion_or_future_trip_in_use`,
  `test_fr_net_05_alternative_stop_of_closed_diversion_not_in_use`,
  `test_nfr_sec_01_passenger_or_anonymous_cannot_deactivate_stop` and
  `test_nfr_rel_02_outbox_failure_keeps_stop_active` pass. (Refs: FR-NET-01, FR-NET-05, FR-NET-06, FR-NET-07,
  NFR-DAT-03, NFR-REL-02, TD-001, TD-003, TD-007, TD-009)
- [x] 3.4 Implement `listAdminStops` ordered by name with the optional `status` filter. Verify integration
  `test_fr_net_01_staff_list_stops_includes_deactivated`, `test_fr_net_01_staff_list_stops_filtered_by_status`,
  `test_fr_net_01_invalid_status_filter_rejected` and `test_nfr_sec_01_passenger_or_anonymous_cannot_list_admin_stops`
  pass, with every item validating against the Stop schema. (Refs: FR-NET-01, NFR-SEC-01, TD-010)

## 4. Lines

- [x] 4.1 Implement `createLine`: take `stops` with `travel_minutes`, trim code and name, reject adjacent repeated
  stops and travel times that are not integers (booleans included), do not start at `0` or decrease, with
  `400 VALIDATION_ERROR`, lock the named stops `FOR SHARE` and answer `422 STOP_NOT_ACTIVE` if any is missing or
  deactivated, insert the line and `line_stops` numbered from 1 with their travel times, map the
  `lines_code_lower_key` violation to `409 LINE_CODE_TAKEN`, write one `core.line.created` event. Verify unit
  `test_fr_net_05_adjacent_repeated_stop_rejected`, `test_fr_net_05_circular_and_out_and_back_sequences_accepted`,
  `test_fr_net_05_invalid_travel_times_rejected` and `test_fr_net_05_equal_travel_times_accepted`, and integration
  `test_fr_net_02_staff_create_line_with_sequence` (body and event validate against the Line and
  `core.line.created` v1 schemas), `test_fr_net_05_invalid_line_input_rejected`,
  `test_fr_net_05_line_code_taken_in_other_case`, `test_fr_net_05_concurrent_line_creation_one_code_one_event`,
  `test_fr_net_05_unknown_or_deactivated_stop_in_sequence_rejected`,
  `test_nfr_sec_01_passenger_cannot_create_line` and `test_fr_net_02_database_down_create_line_unavailable` pass.
  (Refs: FR-NET-02, FR-NET-05, FR-NET-06, NFR-SEC-01, NFR-ARC-04, TD-004, TD-005, TD-007, TD-008, TD-009)
- [x] 4.2 Implement `updateLine`: lock the line `FOR UPDATE`, `404 LINE_NOT_FOUND`, `422 LINE_NOT_ACTIVE`, the
  sequence and travel-time rules of 4.1, replace `line_stops` when the stops or their travel times change; no-op
  (code, name, and stops with travel times equal) without event, otherwise one `core.line.updated` event. Remove
  the outdated marking: `mark_outdated_schedules` from service and repository, and the tests
  `test_fr_net_07_sequence_change_marks_schedule_outdated_trips_unchanged`,
  `test_fr_net_07_reverted_sequence_clears_outdated` and `test_fr_net_07_rename_keeps_outdated_marks`. Verify unit
  `test_fr_net_06_line_update_without_change_writes_no_event` (same travel times included) and integration
  `test_fr_net_02_staff_rename_line`, `test_fr_net_02_replace_stop_sequence`,
  `test_fr_net_02_travel_time_change_is_one_update_event`,
  `test_fr_net_02_update_deactivated_or_unknown_line_rejected` and `test_nfr_sec_01_passenger_cannot_update_line`
  pass, and that no test or code references `outdated` in `core/network/`.
  (Refs: FR-NET-02, FR-NET-05, FR-NET-06, NFR-SEC-01, TD-001, TD-007, TD-008, TD-009)
- [x] 4.3 Implement `deactivateLine`: lock the line `FOR UPDATE`, answer `422 LINE_IN_USE` while a `scheduled`
  trip of the line has a stop time with `expected_at >= now`, repeat returns the current snapshot without event,
  otherwise one `core.line.deactivated` event; keep `line_stops`, schedules and trips. Verify integration
  `test_fr_net_02_deactivate_line_without_remaining_trips`, `test_fr_net_02_line_with_trips_to_run_in_use`,
  `test_nfr_dat_03_trip_of_previous_service_day_keeps_line_in_use`,
  `test_fr_net_02_repeated_line_deactivation_writes_no_event` and
  `test_nfr_sec_01_passenger_or_anonymous_cannot_deactivate_line` pass. (Refs: FR-NET-02, FR-NET-05, FR-NET-07,
  NFR-DAT-03, NFR-SEC-01, TD-001, TD-002, TD-003, TD-009)
- [x] 4.4 Implement `listAdminLines` ordered by code with the optional `status` filter. Verify integration
  `test_fr_net_02_staff_list_lines_filtered_by_status` and
  `test_nfr_sec_01_passenger_or_anonymous_cannot_list_admin_lines` pass, with every item validating against the
  Line schema. (Refs: FR-NET-02, NFR-SEC-01, TD-010)
- [x] 4.5 Add the race tests for TD-007 with two connections ordered by a barrier, not by sleeping: verify
  `test_fr_net_05_stop_deactivation_races_line_update_no_deactivated_stop_on_active_line` (both orders: exactly
  one succeeds with the other answering `STOP_IN_USE` or `STOP_NOT_ACTIVE`, and afterwards no active line holds a
  deactivated stop) and `test_fr_net_02_concurrent_edits_of_one_line_last_write_wins_two_events` pass.
  (Refs: FR-NET-05, NFR-REL-03, TD-007)
- [x] 4.6 Add a README section on managing the network as staff: the eight endpoints, required coordinates,
  case-insensitive line codes, travel times per stop (`0` for the first, never decreasing) and that they reach trips
  only once schedules exist (FEAT-CORE-04), permanent deactivation, `STOP_IN_USE` and `LINE_IN_USE` and how to
  resolve them (withdraw schedules first, use a diversion for a temporary closure). Remove the outdated-schedules
  text. Verify each documented request runs as written against `make compose-up` with a staff token from
  `core.accounts.bootstrap_staff`. (Refs: FR-NET-01, FR-NET-02, FR-NET-07, NFR-MNT-01, TD-008)
- [x] 4.7 Reject `travel_minutes` above `1440` in the service rule shared by `createLine` and `updateLine` with
  `400 VALIDATION_ERROR`. Add `0, 30, 1441` to unit `test_fr_net_05_invalid_travel_times_rejected`, add unit
  `test_fr_net_05_travel_time_of_24_hours_accepted` (`0, 30, 1440`), and add the bound to the README section of
  4.6. Verify `python -m pytest core/tests/test_network_service.py` passes. (Refs: FR-NET-02, FR-NET-05, TD-008)
- [x] 4.8 Fix a line's code at creation: the `updateLine` handler rejects `code` as an unknown field with
  `400 VALIDATION_ERROR`; drop `code` from `update_line` in service and repository and from the no-op comparison.
  Change the rename part of `test_fr_net_05_line_code_taken_in_other_case` to creation only, and replace any test
  that renames a line's code. Add integration `test_fr_net_07_line_code_cannot_change` (`PATCH` with `code` answers
  `400`, the line keeps its code, no event is written). In the README section of 4.6, state that the code is fixed
  and how to replace a line (create the new one, move its schedules, deactivate the old one). Verify
  `python -m pytest core/tests/test_network_service.py core/tests/integration/test_network_endpoints.py` passes.
  (Refs: FR-NET-02, FR-NET-07, TD-009, TD-011)
- [x] 4.9 Answer a lock wait that runs out with `409 CONCURRENT_CHANGE`: start the transactions of `updateStop`,
  `deactivateStop`, `createLine`, `updateLine` and `deactivateLine` with `SET LOCAL lock_timeout = '100ms'`; in the
  repository, turn `psycopg.errors.LockNotAvailable` into a `ConcurrentChange` domain error inside the connection
  block, so `core/database.py` does not wrap it as `DependencyUnavailable`; map it to `409 CONCURRENT_CHANGE` in the
  handler. Add integration `test_nfr_rel_03_lock_wait_past_timeout_is_concurrent_change` (a second connection holds
  `FOR UPDATE` on a stop, ordered by a barrier, not by sleeping; deactivating it answers `409`, the stop stays active,
  no event is written) and keep `503 DEPENDENCY_UNAVAILABLE` for a statement timeout without a lock wait. Add the
  retry advice to the README section of 4.6. Verify the race tests of 4.5 and
  `test_fr_net_05_concurrent_line_creation_one_code_one_event` still pass.
  (Refs: FR-NET-05, NFR-REL-03, TD-007, TD-012)
- [x] 4.10 Write network events with `event_version` 2: give `platform_common.events.event_envelope` an
  `event_version` argument that defaults to `1`, and pass `2` from the network service. Add unit
  `test_fr_net_06_network_events_use_version_2` (all six event types), extend integration
  `test_fr_net_01_staff_create_stop` and `test_fr_net_02_staff_create_line_with_sequence` so the outbox event has
  `event_version` 2 and validates against its v2 schema, and verify
  `python -m pytest core/tests/test_network_service.py core/tests/integration/test_network_endpoints.py tests/test_messaging.py`
  passes. (Refs: FR-NET-06, NFR-COM-08, TD-013)

## 5. Integration and review

- [x] 5.1 Run `make lint`, `make test`, `make test-integration` and
  `openspec validate add-network-management --strict`; verify all exit 0. (Refs: NFR-TST-01, NFR-TST-02,
  NFR-TST-05)
- [x] 5.2 Write `review.md` in this change folder with Claim, Command, Exit code and Verdict (PASS or DEFERRED) for
  each requirement and task, replacing the evidence of reopened tasks and the FR-NET-07 claim on outdated marking.
  The FR-NET-07 row claims stable ids and fixed line codes (TD-011), with names and coordinates shown as current by
  decision; add evidence for 1.6, 4.8 and 4.9; replace the reviewer note on lock waits with TD-012; add evidence for
  1.7 and 4.10 and replace the rationale for keeping `event_version` 1 with TD-013; use the test counts of this run,
  matching the pull request body.
  Expected DEFERRED claims, each with a follow-up: publishing network events from the outbox (FEAT-CORE-07 relay),
  the line lock when publishing a schedule (FEAT-CORE-04, #51), line edits reaching future trips through travel
  times (FEAT-CORE-04, #51), the alternative stop lock when saving a diversion (FEAT-CORE-06, #53), staff network
  screens with travel times in the line form (FEAT-WEB-06, #61), notification accepting `core.stop.*` and
  `core.line.*` v2 before the relay publishes them (#86, #84). (Refs: NFR-MNT-01, NFR-TST-09)

## Workflow follow-up

- Inform the notification and web owners in the pull request that stop coordinates are now required, that lines
  take and return `stops` with `travel_minutes` instead of `stop_ids`, that `LINE_IN_USE`, `LINE_NOT_ACTIVE` and
  `CONCURRENT_CHANGE` are new error codes, and that `LineUpdate` no longer takes `code`; interface changes need
  their approval.
- Record the FR-NET-07 decision (TD-011: stable ids and fixed line codes, names and coordinates shown as current) on
  #50 and get the team's agreement before merge.
- Update the pull request body: drop the "Stacked on #83" note, keep `Closes #50` so the issue is linked, and use the
  test counts of `review.md`.
- Note on #51 that publishing a schedule must lock its line `FOR SHARE` and check it is active; that departures
  must stay within `00:00`-`23:59`, so that with travel times of at most `1440` stop times stay within `47:59`; that trips are
  generated from departure plus the line's travel times and a line edit recomputes future, unstarted trips, which
  modifies the `platform-foundation` rule that `scheduled_at` never changes; and that it decides what becomes of
  `schedule_stops` and `schedules.outdated`, which this change no longer writes.
- Note on #53 that registering or updating a diversion must lock its alternative stops `FOR SHARE` and check they
  are active.
- Note on #61 that the line form needs a travel time for each stop (`0` for the first, never decreasing, at most
  `1440`) and that
  web should ask staff to confirm before saving a sequence that repeats a stop.
- Reply to the notification owner's review on #93 with the decision to publish `core.stop.*` and `core.line.*` v2
  (TD-013) and what notification moves before FEAT-CORE-07 publishes network events: one validator per event type
  and version in the #86 worker, and `line-v2` and `stop-v2` in the #84 contract.
- Update the pull request body: the contracts section and the notification owner note say `event_version` stays 1;
  replace that with the v2 schemas of TD-013.
- Archive the change as the last commit of the implementation pull request, after a human asks.
