# Tasks

## 1. Occupancy contract and reads

- [x] 1.1 Complete the existing public and staff GET descriptions and examples in Ticketing OpenAPI. Specify history bounds and 503 responses. Run `test_fr_occ_05_occupancy_contract` and request the Web owner's review for #59, including the cold-read timeout behaviour. (Refs: FR-OCC-04, FR-OCC-05, NFR-COM-05, NFR-SEC-01, TD-001)
- [x] 1.2 Implement snapshot lookup and persist successful Core backfill without replacing a newer local row. Verify scheduled capacity and baseline zero in `test_fr_occ_01_known_trip_capacity`. Verify known trips during an outage, definitive 404, Core exhaustion and PostgreSQL errors in `test_nfr_com_05_occupancy_backfill`. (Refs: FR-OCC-01, FR-OCC-03, NFR-COM-05, TD-001)
- [x] 1.3 Implement the public estimate and staff history APIs. Run `test_fr_occ_03_current_occupancy`, `test_fr_occ_04_occupancy_history`, `test_nfr_sec_01_occupancy_history_access` and `test_nfr_com_05_occupancy_history_storage_failure` on PostgreSQL. Cover empty history, invalid bounds and historical capacity. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-05, NFR-SEC-01, NFR-COM-05, TD-001)
- [ ] 1.4 Wire the Ticketing trip queue to persisted snapshot updates. Verify that newer Core trip events refresh cached capacity and that replay and older snapshots leave it intact in `test_fr_occ_01_refresh_cached_trip_capacity`. (Refs: FR-OCC-01, FR-OCC-03, NFR-COM-02, TD-001)

## 2. Projection and alighting

- [x] 2.1 Implement the bounded projection loop inside Ticketing using committed accepted validations and the existing observation constraints. Verify accepted and rejected decisions in `test_fr_occ_02_project_boarding`, concurrent retries and restart after rollback in `test_fr_occ_06_projection_is_idempotent`, and capacity bounds in `test_fr_occ_03_capacity_bounds`. Verify failure isolation and retry in `test_fr_occ_02_projection_isolates_failed_trip` and `test_fr_occ_02_worker_retries_after_unexpected_scan_failure`. (Refs: FR-OCC-02, FR-OCC-03, FR-OCC-06, NFR-COM-02, TD-002)
- [ ] 2.2 Confirm the terminal alighting rule with the team before implementation and record the agreement in the design. Verify the cutoff, delayed processing and reset replay in `test_fr_occ_07_terminal_alighting` and overnight and daylight-saving cutoffs in `test_nfr_dat_03_occupancy_cutoff`. (Refs: FR-OCC-07, NFR-DAT-03, TD-003)
- [ ] 2.3 Verify the deployed Ticketing pipeline from a #37 HTTP boarding decision to updated public occupancy. Replay the validation and verify a single contribution in `test_fr_occ_02_accepted_validation_updates_occupancy`. Retain the issue open until this test passes. (Refs: FR-OCC-02, FR-OCC-03, FR-OCC-06, TD-002)

## 3. Verification

- [ ] 3.1 Document read semantics, projection recovery and rollback in `docs/ticketing.md`. Run the contract, Ticketing PostgreSQL, deployment smoke and strict OpenSpec checks. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-06, FR-OCC-07, NFR-COM-05, TD-001, TD-002, TD-003)
- [ ] 3.2 Write `review.md` with commands, exit codes, reviews and AI-assisted rework. Give each claim a PASS or DEFERRED verdict with a reason and follow-up for each deferral. (Refs: FR-OCC-01, FR-OCC-02, FR-OCC-03, FR-OCC-04, FR-OCC-05, FR-OCC-06, FR-OCC-07, NFR-COM-02, NFR-COM-05, NFR-SEC-01, NFR-DAT-01, NFR-DAT-03)
