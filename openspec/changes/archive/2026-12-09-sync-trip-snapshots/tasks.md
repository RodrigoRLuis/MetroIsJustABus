# Tasks

## 1. Snapshot handling

- [x] 1.1 Connect the existing contract validation and snapshot parser to a transactional inbox and monotonic trip upsert. Verify capacity changes, concurrent duplicate deliveries, older versions, older REST backfills and rollback with `test_fr_occ_01_apply_trip_capacity_event`, `test_nfr_com_06_duplicate_trip_delivery`, `test_nfr_rel_06_older_trip_snapshot_is_ignored` and `test_nfr_com_05_trip_delivery_rolls_back`. (Refs: FR-OCC-01, FR-OCC-03, NFR-ARC-04, NFR-COM-02, NFR-COM-06, NFR-REL-06, TD-001)

## 2. Worker and deployment

- [x] 2.1 Run the consumer against the existing Ticketing queue and configure its broker URL. Verify acknowledgement after commit, dead-lettering, retry and isolation of a broker outage from the HTTP service with `test_nfr_com_02_trip_worker_uses_assigned_queue`, `test_nfr_com_05_trip_worker_retries_uncommitted_delivery` and `test_nfr_com_05_cached_occupancy_survives_broker_outage`. Validate Compose and update `docs/ticketing.md`. (Refs: FR-OCC-03, NFR-ARC-04, NFR-COM-02, NFR-COM-04, NFR-COM-05, NFR-COM-06, TD-002)

## 3. Cross-component integration

- [x] 3.1 Exercise a real Core capacity update through the outbox and RabbitMQ against a previously cached trip. Verify current occupancy changes bounds while history keeps the previous capacity, duplicate and reordered deliveries remain safe and an accepted boarding still projects once. Run `test_fr_occ_03_core_capacity_update_reaches_occupancy` and the existing `test_fr_val_04_committed_boarding_projects_once`. (Refs: FR-OCC-01, FR-OCC-03, FR-OCC-04, NFR-COM-02, NFR-COM-06, NFR-REL-06, TD-001, TD-002)
- [x] 3.2 Run the worker, PostgreSQL and RabbitMQ tests, the occupancy regressions, lint, Compose validation and strict OpenSpec validation. Record reproducible commands, exit codes and PASS or DEFERRED verdicts in `review.md`, with follow-ups for deferred claims. (Refs: FR-OCC-01, FR-OCC-03, FR-OCC-04, NFR-COM-05, NFR-REL-06, TD-001, TD-002)

## 4. Terminal alighting

- [x] 4.1 Add the terminal cutoff and observation marker and update the occupancy contract. Verify migration of cached trips and empty or diverted terminal cases with `test_nfr_dat_01_terminal_migration_preserves_history` and `test_fr_occ_07_terminal_arrival_uses_last_served_stop`. (Refs: FR-OCC-07, NFR-DAT-01, NFR-DAT-03, TD-003)
- [x] 4.2 Report zero at the cutoff and project the final observation. Verify delays, concurrency, retries and late boardings with `test_fr_occ_07_current_occupancy_is_zero_at_terminal`, `test_fr_occ_07_terminal_observation_is_unique` and `test_fr_occ_07_terminal_uses_latest_scheduled_snapshot`. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-07, NFR-DAT-03, TD-003)
- [x] 4.3 Run contract, PostgreSQL and RabbitMQ regressions, lint, Compose and strict OpenSpec validation. Record results in `review.md`. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-07, TD-003)
