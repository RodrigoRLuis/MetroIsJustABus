## 1. Contracts and independent verification

- [x] 1.1 Extend the Ticketing OpenAPI document for #34–#38. Specify resource fields, inputs, response schemas and examples, permissions, history filters, idempotency, conflicts and backfill failure. Add test_nfr_com_03_ticketing_examples, test_nfr_com_03_ticketing_access, test_nfr_com_03_ticketing_retry and test_nfr_com_03_backfill_failure_contract. (Refs: NFR-COM-03, NFR-TST-04, TD-002)
- [x] 1.2 Document the existing Core trip API, trip events, ordering and recovery. Verify payload compatibility with test_nfr_tst_04_ticketing_trip_contract against the producer schemas. (Refs: NFR-ARC-04, NFR-TST-04, TD-003)

## 2. Owned persistence

- [x] 2.1 Document tables, relationships, identifiers, ownership, retention, access privileges and rollback. Implement matching forward and rollback SQL in migration 003. (Refs: NFR-ARC-04, NFR-DEP-08, TD-001)
- [x] 2.2 Verify fresh install, populated upgrade, repeat apply and rollback using disposable PostgreSQL and the project migration runner in test_nfr_dep_08_ticketing_migration. Exercise application-role writes and verify test_nfr_arc_04_duplicate_purchase_issuance and test_nfr_arc_04_missing_revision with database constraints. (Refs: NFR-ARC-04, NFR-DEP-08, TD-001)

## 3. Evidence

- [x] 3.1 Write review.md with fresh contract and migration results, command exit codes, strict OpenSpec validation and a PASS or justified DEFERRED verdict with follow-up for each claim. (Refs: NFR-TST-04, NFR-DEP-08)
