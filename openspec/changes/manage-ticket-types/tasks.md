## 1. Contract and validation

- [ ] 1.1 Align the four catalogue operations and TypeInput constraints in contracts/openapi/ticketing-v1.yaml with the scenarios, including the required POST header, original 201 replay, 400/409/503 examples, nonblank text and inclusive integer bounds. Check both endpoints at and outside each numeric limit. Document compatibility impact and request review from the Web owner. Verify requests and responses with test_fr_tkt_01_ticket_type_contract and test_fr_tkt_02_public_catalogue_contract. (Refs: FR-TKT-01, FR-TKT-02, TD-002)
- [x] 1.2 Implement configuration validation and unit tests including test_fr_tkt_01_invalid_configuration for invalid fields, blanks, bounds and unexpected properties. (Refs: FR-TKT-01, TD-002)

## 2. Ticketing application

- [x] 2.1 Implement transactional creation, revision and availability updates against migration 003. Exercise PostgreSQL in test_fr_tkt_01_repeat_put, test_fr_tkt_01_concurrent_updates and test_fr_tkt_09_issued_terms_survive_update. (Refs: FR-TKT-01, FR-TKT-09, TD-001)
- [x] 2.2 Register staff POST and PUT in the Flask factory. Verify signed JWTs locally and exercise success, 401, 403, invalid configurations and unknown IDs in test_fr_tkt_01_staff_maintains_ticket_type and test_nfr_sec_01_staff_access. (Refs: FR-TKT-01, NFR-SEC-01, TD-003)
- [x] 2.3 Implement public list and detail queries and handlers. Verify empty, active, deactivated and unknown cases with test_fr_tkt_02_public_catalogue. Verify database unavailability returns 503 in test_fr_tkt_02_catalogue_database_unavailable. (Refs: FR-TKT-02, TD-002)

- [x] 2.4 Add the versioned request-record migration and rollback. Verify upgrade, previous-version compatibility and application-role access. Implement atomic staff-scoped creation and replay. Exercise identical concurrent requests, later edits, process restart, different staff, missing keys and conflicting payloads in test_nfr_com_06_staff_creation_replay. (Refs: NFR-COM-06, FR-TKT-01, TD-001)
- [x] 2.5 Interrupt the real PostgreSQL transaction after the parent insert and before the revision write. In test_fr_tkt_01_creation_rolls_back, verify the HTTP 503 error, absence of parent, revision and key, and one successful retry with that key. (Refs: FR-TKT-01, NFR-COM-06, TD-001)

## 3. Acceptance and evidence

- [x] 3.1 Document delivered endpoints and run HTTP acceptance against a running Ticketing instance and real PostgreSQL. Supply the idempotency header in staff creation tests. Cover authenticated create, anonymous consultation, staff revision and deactivation in test_fr_tkt_01_catalogue_workflow. Verify the stored purchase revision after update in test_fr_tkt_09_issued_terms_survive_update. Run relevant existing tests, lint and strict OpenSpec validation. (Refs: FR-TKT-01, FR-TKT-02, FR-TKT-09, NFR-SEC-01)
- [x] 3.2 Write review.md with fresh commands, exit codes, a PASS or DEFERRED verdict for each claim, rationale and follow-up for any deferral, and AI-assisted rework. (Refs: FR-TKT-01, FR-TKT-02, FR-TKT-09, NFR-SEC-01)
