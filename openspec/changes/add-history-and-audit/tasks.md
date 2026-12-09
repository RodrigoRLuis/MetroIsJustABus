# Tasks

Test names below are the names that the acceptance and failure tests carry. They live in these files:

- unit tests:
  - the audit writer, the read service and the anonymisation: new `core/tests/test_audit.py`, with fake stores and
    an injected clock;
  - the services that record entries: the existing `core/tests/test_network_service.py`,
    `test_schedule_service.py` and `test_disruption_service.py`, with a fake `AuditLog`;
  - the handlers without a database: new `core/tests/test_audit_api.py`;
- integration tests against real PostgreSQL:
  - new `core/tests/integration/test_audit_endpoints.py`: entries per operation, failure, read;
  - new `core/tests/integration/test_history.py`: FR-HIS-01;
  - the existing `test_core_schema.py` (privileges) and `test_trip_endpoints.py` (the `stop_id` filter);
- contract tests: `tests/test_contracts.py`.

All tests inject the clock (`testsupport/clock.py`), and none sleeps or reads the real clock. Every response in the
endpoint tests is checked against `core-v1.yaml` with `testsupport.contracts.validate_response`. Every stored entry
is checked against `audit-entry-v1.schema.json`. Unit tests run with `make test`, endpoint tests with
`make test-integration`.

## 1. Base branch

- [ ] 1.1 Refresh the stack:
  - merge the latest `feat/add-disruption-management` into `feat/add-event-publishing`, and that into this branch;
  - resolve conflicts on each branch.

  Then verify on this branch:
  - `core/worker.py` exists, with its task list;
  - `core/migrations/011_outbox_retention.sql` and `docs/data-retention.md` exist;
  - `listAdminDisruptions` and `getAdminDisruption` are implemented;
  - `make test` and `make test-integration` pass before any change.

  If FEAT-CORE-07 has not reached that state, stop and ask before going on.
  (Refs: FR-HIS-02, NFR-DAT-01, TD-006, TD-007)

## 2. Contracts

- [x] 2.1 Add `contracts/schemas/audit-entry-v1.schema.json` with these fields:
  - `audit_entry_id`, `occurred_at` (`utc_instant`), `actor_account_id` (uuid or null) and `correlation_id`;
  - `entity_type`: the five types; `entity_id`;
  - `action`: the eight actions;
  - `snapshot`: an object, described per `entity_type`.

  Give it an example of each entity type, one of them anonymised, and `x-consumers: [web]`.
  (Refs: FR-HIS-03, NFR-SEC-06, TD-003, TD-008, TD-011)
- [x] 2.2 In `contracts/openapi/core-v1.yaml`:
  - add `GET /api/v1/admin/audit-entries` (`listAuditEntries`, `x-feature: FEAT-CORE-08`, staff security) with:
    - the filters, order and cursor of TD-007;
    - responses `200 AuditEntryPage`, `400`, `401`, `403` and `503`;
  - add the optional `stop_id` parameter to `listTrips`, and extend its description with TD-009;
  - change nothing else.

  Add these tests to `tests/test_contracts.py`:
  - `test_fr_his_02_audit_read_staff_only_and_paged`: staff security, the declared codes, `AuditEntryPage` items
    that reference the new schema;
  - `test_fr_his_02_list_trips_accepts_stop_id`.

  Verify `python -m pytest tests/test_contracts.py` passes, including the compatibility gate and the example
  validation. (Refs: FR-HIS-02, FR-HIS-03, NFR-SEC-01, NFR-COM-03, TD-007, TD-009, TD-011)

## 3. Migration

- [x] 3.1 Add `core/migrations/012_audit_entries.sql` and its rollback. It does the following:
  - creates the table of TD-003, with check constraints on `entity_type` and `action`;
  - creates the indexes on `occurred_at` and on `(entity_type, entity_id, occurred_at)`;
  - runs `REVOKE UPDATE, DELETE ON audit_entries FROM core_app`;
  - runs `GRANT UPDATE (actor_account_id) ON audit_entries TO core_app`.

  Extend `core/tests/integration/test_core_schema.py`, connecting as `core_app`:
  - `test_fr_his_03_app_role_cannot_delete_audit_entry`;
  - `test_fr_his_03_app_role_cannot_rewrite_audit_entry`, one case each for `snapshot`, `action`, `entity_id` and
    `occurred_at`;
  - `test_nfr_dat_01_app_role_can_anonymise_actor`;
  - a check that the rollback drops the table.

  Verify with `make test-integration`. (Refs: FR-HIS-03, FR-HIS-01, NFR-SEC-06, NFR-DAT-01, TD-001, TD-003, TD-004)

## 4. Recording staff changes

- [x] 4.1 Add `core/audit/`:
  - the `AuditLog(connection, actor_account_id).record(...)` writer of TD-005, which raises
    `DependencyUnavailable` on a database error, like `Outbox.append`;
  - the `AuditRecorder` protocol that the services take.

  Unit tests in `core/tests/test_audit.py`:
  - `test_fr_his_03_record_stores_actor_snapshot_and_correlation`;
  - `test_fr_his_03_record_failure_is_dependency_unavailable`.

  Verify with `make test`. (Refs: FR-HIS-03, TD-001, TD-005)
- [x] 4.2 Record the six network commands in `NetworkService`, and pass the actor from the staff handlers in
  `core/network/api.py`. Unit tests in `test_network_service.py`:
  - `test_fr_his_03_network_commands_record_one_entry_each`;
  - `test_fr_his_03_network_no_op_records_nothing`: an unchanged update, and a repeated deactivation.

  Endpoint tests in `test_audit_endpoints.py`:
  - `test_fr_his_03_stop_changes_recorded`;
  - `test_fr_his_03_line_changes_recorded`;
  - `test_fr_his_03_line_edit_recompute_writes_one_entry`, on a 90-day schedule, with the entry's correlation id
    equal to that of every outbox row.

  Verify with `make test` and `make test-integration`. (Refs: FR-HIS-03, NFR-SEC-01, TD-002, TD-005)
- [x] 4.3 Record the three schedule commands in `ScheduleService`. `create` takes `correlation_id` and takes `now`
  once. A draft withdrawal records `withdrawn` but writes no event. Unit tests in `test_schedule_service.py`:
  - `test_fr_his_03_schedule_commands_record_one_entry_each`;
  - `test_fr_his_03_draft_create_and_discard_recorded_without_event`;
  - `test_fr_his_03_repeated_publish_or_withdraw_records_nothing`.

  Endpoint test: `test_fr_his_03_schedule_changes_recorded`. Verify with `make test` and `make test-integration`.
  (Refs: FR-HIS-03, TD-002, TD-005)
- [x] 4.4 Record `overrideTripCapacity` in `TripService`, with action `capacity_overridden`; the same capacity
  again records nothing. Endpoint tests:
  - `test_fr_his_03_capacity_override_recorded`;
  - `test_fr_his_03_same_capacity_records_nothing`.

  Verify with `make test-integration`. (Refs: FR-HIS-03, FR-OCC-01, TD-002, TD-005)
- [x] 4.5 Record the four disruption commands in `DisruptionWriter`. The `Idempotency-Key` replay branch and an
  unchanged update record nothing, and the preview never records. Unit tests in `test_disruption_service.py`:
  - `test_fr_his_03_disruption_commands_record_one_entry_each`;
  - `test_fr_his_03_replayed_registration_records_nothing`;
  - `test_fr_his_03_preview_records_nothing`.

  Endpoint tests:
  - `test_fr_his_03_disruption_changes_recorded`;
  - `test_fr_his_03_replayed_key_keeps_one_entry`.

  Verify with `make test` and `make test-integration`. (Refs: FR-HIS-03, NFR-COM-06, TD-002, TD-005)
- [ ] 4.6 Add the failure and rejection tests to `test_audit_endpoints.py`:
  - `test_fr_his_03_audit_write_failure_rolls_back_stop_creation`: `REVOKE INSERT ON audit_entries`; the request
    answers 503 `DEPENDENCY_UNAVAILABLE`, and no stop, no outbox row and no entry exists;
  - `test_fr_his_03_audit_write_failure_rolls_back_line_recompute`: the line, its trips and the outbox are
    unchanged;
  - `test_fr_his_03_rejected_requests_record_nothing`: `400`, `404`, `409 IDEMPOTENCY_CONFLICT`, `422 STOP_IN_USE`,
    `422 DISRUPTION_CLOSED`;
  - `test_nfr_sec_01_passenger_or_anonymous_write_records_nothing`.

  Add `test_fr_his_03_only_anonymisation_updates_audit_entries` to `core/tests/test_audit.py`. It scans `core/` for
  SQL that updates `audit_entries`, and allows only the anonymisation statement (TD-004).

  Verify with `make test` and `make test-integration`. (Refs: FR-HIS-03, NFR-REL-01, NFR-SEC-01, TD-001, TD-004)

## 5. Audit read

- [ ] 5.1 Generalise the cursor helpers of `core/trips/api.py` so that they take the key fields; the trip cursor
  stays byte-compatible, and the existing trip tests pass unchanged.

  Then add `GET /api/v1/admin/audit-entries`:
  - a handler in `core/audit/api.py`, registered in `core/app.py`;
  - the read service and the repository query, keyset on `(occurred_at, audit_entry_id)` descending;
  - `from` must be before `until`, and any malformed filter answers 400.

  Handler unit tests in `core/tests/test_audit_api.py`:
  - `test_nfr_sec_01_audit_read_requires_token` (401);
  - `test_nfr_sec_01_audit_read_forbidden_to_passenger` (403);
  - `test_fr_his_02_audit_filters_validated`: unknown type, malformed ids, an instant without a zone, a foreign
    cursor, a limit out of range, and `from` at or after `until`.

  Endpoint tests in `test_audit_endpoints.py`:
  - `test_fr_his_02_audit_entries_newest_first`;
  - `test_fr_his_02_entity_history_over_date_range`;
  - `test_fr_his_02_filter_by_actor`;
  - `test_nfr_dat_03_audit_bounds_with_offset_compared_in_utc`;
  - `test_fr_his_02_paging_returns_each_entry_once` (250 entries);
  - `test_fr_his_02_new_entry_while_paging_skips_nothing`;
  - `test_nfr_sec_06_audit_read_returns_no_name_or_email`;
  - `test_nfr_com_05_audit_read_database_down_503`;
  - `test_fr_his_02_audit_read_at_yearly_volume`: 100,000 entries, an actor filter; record the time in `review.md`.

  Verify with `make test` and `make test-integration`. (Refs: FR-HIS-02, FR-HIS-03, NFR-SEC-01, NFR-SEC-06,
  NFR-DAT-03, TD-007, TD-008)

## 6. Trips at a stop

- [ ] 6.1 Add the `stop_id` filter to `TripFilter`, to the handler of `GET /api/v1/trips` and to
  `TripRepository.find_trips` (TD-009). Endpoint tests in `test_trip_endpoints.py`:
  - `test_fr_his_02_trips_at_stop_over_service_days`: both lines, any status, a diverted `not_served` stop
    included, and no other trip;
  - `test_fr_his_02_trips_at_unknown_stop_empty`;
  - `test_fr_his_02_trips_stop_filter_pages_with_cursor`;
  - `test_fr_his_02_trips_malformed_stop_id_400`.

  Verify with `make test-integration`. (Refs: FR-HIS-02, NFR-COM-01, TD-009)

## 7. Retention

- [ ] 7.1 Add the anonymisation task `core/audit/anonymise.py` (TD-006): a cutoff of two calendar years before the
  injected now in UTC (29 February maps to 28 February), and batches of 500 in separate transactions. Register it
  in `core/worker.py` with a 24 h interval. Unit tests in `core/tests/test_audit.py`:
  - `test_nfr_dat_01_cutoff_two_calendar_years_utc`, including 29 February;
  - `test_nfr_dat_01_anonymise_batches_until_done`.

  Integration tests in `test_audit_endpoints.py`:
  - `test_nfr_dat_01_only_entries_older_than_two_years_anonymised`, covering the three boundary instants of the
    spec and every other field unchanged;
  - `test_nfr_dat_01_anonymise_twice_changes_nothing`;
  - `test_nfr_dat_01_anonymise_2500_entries_in_batches`;
  - `test_nfr_dat_01_interrupted_run_keeps_committed_batches`: the database fails after one batch, and the next
    run finishes;
  - `test_nfr_dat_03_entry_in_repeated_hour_compared_in_utc`.

  Add a worker test, `test_nfr_dat_01_anonymise_failure_does_not_stop_other_tasks`, in FEAT-CORE-07's worker test
  file.

  Verify with `make test` and `make test-integration`. (Refs: NFR-DAT-01, NFR-SEC-06, FR-HIS-01, NFR-DAT-03, TD-006)
- [ ] 7.2 Add the `audit_entries` row of TD-006 to `docs/data-retention.md`. Check that the rows for trips,
  schedules, stops, lines and disruptions say "kept indefinitely", and report any drift instead of fixing another
  change's text silently. Verify by reading the table against design TD-006. (Refs: NFR-DAT-01, FR-HIS-01, TD-006)

## 8. History kept (FR-HIS-01)

- [ ] 8.1 Add `core/tests/integration/test_history.py` with these API-level acceptance tests, using an injected
  clock:
  - `test_fr_his_01_withdrawn_schedule_keeps_its_trips`;
  - `test_fr_his_01_line_edit_keeps_started_trip_past_midnight` (service day `2026-12-07`, `24:10`, now
    `2026-12-08T00:15:00Z`);
  - `test_fr_his_01_schedule_change_keeps_started_trip_across_dst` (`2026-10-25`, `00:50`);
  - `test_fr_his_01_disruption_after_trip_finished_changes_nothing`;
  - `test_fr_his_01_resolved_and_withdrawn_disruptions_stay_readable`, through `getAdminDisruption` and
    `listAdminDisruptions`;
  - `test_fr_his_01_deactivated_stop_and_line_stay_readable`.

  If one fails, stop: it is a defect of an earlier change, and is fixed there with its spec (TD-010). Verify with
  `make test-integration`. (Refs: FR-HIS-01, NFR-DAT-03, TD-010)

## 9. Documentation and review

- [ ] 9.1 Add an "Audit trail" section to `README.md`, after "Disruptions as staff". It covers:
  - what is recorded and what is not;
  - the read with a `curl` example;
  - anonymisation after two years;
  - that the actor is an id only.

  Add a `core/audit/__init__.py` docstring. Verify the `curl` example against the local compose stack.
  (Refs: FR-HIS-02, FR-HIS-03, NFR-DAT-01)
- [ ] 9.2 Run the full suites and `openspec validate add-history-and-audit --strict`. Verify that `make test`,
  `make test-integration`, `python -m pytest tests/test_contracts.py` and the validation all exit 0.
  (Refs: FR-HIS-01, FR-HIS-02, FR-HIS-03)
- [ ] 9.3 Write `review.md` in the change folder:
  - one claim per spec requirement and per failure scenario, each with the command run, its exit code and a PASS
    or DEFERRED verdict, with the reason and follow-up for any DEFERRED one;
  - the four existing `test_fr_his_01_*` tests next to the new ones;
  - the measured audit read time.

  If the anonymisation task could not be delivered, mark the claim DEFERRED, with the stated limit in
  `docs/data-retention.md` and a follow-up issue (TD-006 fallback). Record web's adoption of the reads as a
  follow-up. (Refs: FR-HIS-01, FR-HIS-02, FR-HIS-03, NFR-DAT-01, NFR-SEC-01, NFR-SEC-06, NFR-DAT-03)

## Workflow follow-up

- Open the PR stacked on FEAT-CORE-07's PR, and say so in its body. Rebase as #116 and FEAT-CORE-07 merge.
- Archive as the last commit of the PR, after `add-disruption-management` and `add-event-publishing` are archived.
