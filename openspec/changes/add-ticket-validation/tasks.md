# Tasks

## 1. Versioned interface

- [x] 1.1 Specify authoritative decision time, supported rejection codes, stop eligibility, idempotency and dependency outcomes in the existing validation contract. Keep both operations marked planned until their handlers are delivered. Verify examples, statuses and roles with `test_fr_val_01_validation_contract` and `test_nfr_com_03_validation_examples`. (Refs: FR-VAL-01, FR-VAL-03, FR-VAL-06, FR-ACC-04, NFR-COM-03, NFR-COM-05, TD-001, TD-002)

## 2. Passenger boarding

- [x] 2.1 Implement the boarding policy using the purchased revision, lifecycle and trip snapshot. Check eligible diversion stops, cancelled and withdrawn trips, missing snapshots, valid and unusable tickets, and UTC boundaries with `test_fr_val_02_boarding_eligibility`, `test_fr_val_03_validation_rejection_reasons`, `test_nfr_dat_03_validation_utc_boundaries` and `test_nfr_com_05_validation_core_backfill`. (Refs: FR-VAL-02, FR-VAL-03, NFR-COM-05, NFR-DAT-03, TD-001)
- [x] 2.2 Add the compatible migration and transactional ledger repository. Verify accepted and rejected rows, persisted lifecycle transitions, concurrent identical retries and conflicting reuse, final-journey races, rollback and historical rows in `test_fr_val_04_accepted_validation_is_recorded`, `test_fr_val_05_validation_consumes_one_journey`, `test_fr_val_06_validation_replays_original_decision`, `test_fr_val_07_concurrent_validations_preserve_journeys`, `test_fr_val_08_rejected_validation_is_recorded`, `test_nfr_rel_01_failed_validation_transaction_rolls_back` and `test_nfr_dat_01_validation_migration_preserves_history`. (Refs: FR-VAL-04, FR-VAL-05, FR-VAL-06, FR-VAL-07, FR-VAL-08, NFR-REL-01, NFR-REL-03, NFR-DAT-01, TD-002)
- [x] 2.3 Register the passenger handler and mark it implemented. Verify input and key validation, 401 and 403, indistinguishable unknown and foreign tickets, response shape and dependency failures with `test_fr_val_01_validation_http_decisions` and `test_nfr_sec_01_validation_requires_owned_passenger_ticket`. (Refs: FR-VAL-01, FR-ACC-04, NFR-SEC-01, NFR-COM-05, TD-001, TD-002)
- [x] 2.4 Enforce the expected trip boarding window. Verify endpoints, midnight and daylight-saving transitions, and rejected boarding without consumption through `test_fr_val_02_trip_boarding_window` and `test_fr_val_02_validation_outside_trip_does_not_consume_journey`. (Refs: FR-VAL-02, FR-VAL-03, NFR-DAT-03, TD-001)
- [x] 2.5 Exclude the last served position from boarding, including after a diversion. Verify the served sequence and 422 without a ledger write or consumption through `test_fr_val_02_terminal_stop_is_arrival_only` and `test_fr_val_02_terminal_validation_has_no_effect`. (Refs: FR-VAL-02, FR-VAL-03, TD-001)

## 3. Staff history

- [ ] 3.1 Record the team decision on the narrow staff read exception in the ADR and invariant 1. Confirm with the Web owner that the versioned history contract covers filters, ordering, pagination, counts and 503. Verify the decision record and `test_fr_val_09_validation_history_contract` before exposing the route. (Refs: FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-COM-03, TD-003)
- [ ] 3.2 Implement staff history and mark the operation implemented. Verify combined filters, same-snapshot totals, original purchased type, timestamp boundaries, empty responses, access denial and storage failures with `test_fr_val_09_staff_validation_history_filters_and_totals`, `test_fr_acc_04_validation_history_is_staff_only`, `test_nfr_dat_03_validation_history_utc_bounds` and `test_nfr_com_05_validation_history_storage_failure`. (Refs: FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-COM-05, NFR-DAT-03, NFR-ARC-04, TD-003)
- [x] 3.3 Add and verify keyset pagination and whole-selection totals in the isolated staff blueprint through `test_fr_val_09_validation_history_contract` and `test_fr_val_09_staff_validation_history_pages`. (Refs: FR-VAL-09, NFR-COM-03, TD-003)

## 4. Integration and evidence

- [x] 4.1 Exercise a real boarding through Ticketing's HTTP endpoint and project the committed ledger using the existing worker. Verify accepted, rejected and replayed requests do not overcount occupancy with `test_fr_val_04_committed_boarding_projects_once`. (Refs: FR-VAL-04, FR-VAL-06, NFR-REL-01, TD-002)
- [ ] 4.2 Run contract, unit and PostgreSQL integration checks, lint and strict OpenSpec validation. Write `review.md` with the command, exit code and PASS or DEFERRED verdict for each claim, and the rationale and follow-up for deferred verification. (Refs: FR-VAL-01, FR-VAL-09, NFR-COM-03, NFR-REL-01, TD-001, TD-002, TD-003)
