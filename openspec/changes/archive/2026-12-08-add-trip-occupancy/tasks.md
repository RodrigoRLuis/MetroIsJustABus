# Tasks

## 1. Occupancy contract and reads

- [x] 1.1 Complete the existing public and staff GET descriptions and examples in Ticketing OpenAPI. Specify history bounds and 503 responses. Run `test_fr_occ_05_occupancy_contract` and request the Web owner's review for #59, including the cold-read timeout behaviour. (Refs: FR-OCC-04, FR-OCC-05, NFR-COM-05, NFR-SEC-01, TD-001)
- [x] 1.2 Implement snapshot lookup and persist successful Core backfill without replacing a newer local row. Verify scheduled capacity and baseline zero in `test_fr_occ_01_known_trip_capacity`. Verify known trips during an outage, definitive 404, Core exhaustion and PostgreSQL errors in `test_nfr_com_05_occupancy_backfill`. (Refs: FR-OCC-01, FR-OCC-03, NFR-COM-05, TD-001)
- [x] 1.3 Implement the public estimate and staff history APIs. Run `test_fr_occ_03_current_occupancy`, `test_fr_occ_04_occupancy_history`, `test_nfr_sec_01_occupancy_history_access` and `test_nfr_com_05_occupancy_history_storage_failure` on PostgreSQL. Cover empty history, invalid bounds and preservation of historical capacity. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-05, NFR-SEC-01, NFR-COM-05, NFR-DAT-01, TD-001)

## 2. Boarding projection

- [x] 2.1 Implement the bounded projection loop inside Ticketing using committed accepted validations and the existing observation constraints. Verify accepted and rejected decisions in `test_fr_occ_02_project_boarding`, concurrent retries and restart after rollback in `test_fr_occ_06_projection_is_idempotent`, and capacity bounds in `test_fr_occ_03_capacity_bounds`. Verify failure isolation and retry in `test_fr_occ_02_projection_isolates_failed_trip` and `test_fr_occ_02_worker_retries_after_unexpected_scan_failure`. (Refs: FR-OCC-02, FR-OCC-03, FR-OCC-06, NFR-COM-02, TD-002)

## 3. Verification

- [x] 3.1 Document read semantics, projection recovery and rollback in `docs/ticketing.md`. Run contract and Ticketing PostgreSQL tests, verify development deployment smoke checks, and validate OpenSpec strictly. (Refs: FR-OCC-03, FR-OCC-04, FR-OCC-06, NFR-COM-05, TD-001, TD-002)
- [x] 3.2 Write `review.md` with commands, exit codes, Web approval and AI-assisted rework. Record the three deferred deliverables in the #38 follow-up. (Refs: FR-OCC-01, FR-OCC-02, FR-OCC-03, FR-OCC-04, FR-OCC-05, FR-OCC-06, NFR-COM-02, NFR-COM-05, NFR-SEC-01, NFR-DAT-01)
