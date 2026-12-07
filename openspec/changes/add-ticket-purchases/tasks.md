## 1. Purchase contract

- [ ] 1.1 Document the purchase-specific success, replay, decline, conflict and dependency responses in Ticketing v1. Keep the existing request and success shapes. Validate examples with test_fr_tkt_03_purchase_contract and request review from Web for #59. (Refs: FR-TKT-03, FR-TKT-04, FR-TKT-05, TD-003)

## 2. Purchase implementation

- [x] 2.1 Implement the injectable local payment decision, validate its setting and wire the default into Compose and .env.example. Verify approve, decline and invalid configuration with test_fr_tkt_04_simulated_payment. (Refs: FR-TKT-04, TD-001)
- [x] 2.2 Implement passenger authorization, request validation, account scoping and error mapping. Cover missing or invalid credentials, wrong role, missing key, invalid body, unknown and inactive types in test_fr_tkt_03_purchase_rejections. (Refs: FR-TKT-03, NFR-SEC-01, TD-003)
- [x] 2.3 Implement the purchase service and transaction-bound repository. Verify binding to the current revision, price, subject, validity and journeys in test_fr_tkt_03_purchase_terms. Verify unique random ticket IDs in test_fr_tkt_08_ticket_identifiers and a committed decline without issuance in test_fr_tkt_04_purchase_declined. (Refs: FR-TKT-03, FR-TKT-04, FR-TKT-08, TD-002)
- [x] 2.4 Exercise PostgreSQL concurrency, same-key conflicts, independent accounts, restart and retries after catalogue or simulator changes in test_fr_tkt_05_purchase_replay. Verify no partial issuance on transaction failure and recovery with the same key in test_nfr_rel_01_purchase_rollback. (Refs: FR-TKT-05, NFR-REL-01, TD-002)

## 3. Acceptance and evidence

- [x] 3.1 Run test_fr_tkt_04_purchase_http from authenticated purchase through approved and declined results with a running Ticketing service and PostgreSQL. Document simulator setup, retries and rollback in docs/ticketing.md. Run related regression, contract, lint, Compose and strict OpenSpec checks. (Refs: FR-TKT-03, FR-TKT-04, FR-TKT-05, FR-TKT-08, TD-003)
- [x] 3.2 Write review.md with commands, exit codes, AI-assisted rework and PASS or DEFERRED for each claim. Name the reason and follow-up for each deferral. (Refs: FR-TKT-03, FR-TKT-04, FR-TKT-05, FR-TKT-08, NFR-SEC-01, NFR-REL-01)
