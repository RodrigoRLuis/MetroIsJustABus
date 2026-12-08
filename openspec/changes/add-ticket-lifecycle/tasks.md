# Tasks

## 1. Contract

- [ ] 1.1 Document lifecycle state values, UTC bounds, equivalent 404 responses and 503 in the existing GET contract. Update and run `test_fr_tkt_06_ticket_contract` before implementing the handlers. Request Web review for #59. (Refs: FR-TKT-06, FR-TKT-07, NFR-SEC-01, NFR-COM-05, NFR-DAT-03, TD-001, TD-002)

## 2. Lifecycle and retrieval

- [x] 2.1 Implement the lifecycle policy with an injected clock. Verify exclusive expiry, exhaustion, terminal states and UTC windows across local midnight and daylight-saving transitions in `test_fr_tkt_07_ticket_lifecycle` and `test_nfr_dat_03_ticket_validity_boundaries`. (Refs: FR-TKT-07, NFR-DAT-03, TD-002)
- [x] 2.2 Implement account-scoped repository queries and register the read-only ticket blueprint. Verify list, detail, history, purchased revision and empty accounts on PostgreSQL in `test_fr_tkt_06_ticket_retrieval`. Verify auth, foreign and unknown tickets in `test_nfr_sec_01_ticket_access`, and database failure and retry in `test_nfr_com_05_ticket_storage_unavailable`. (Refs: FR-TKT-06, NFR-SEC-01, NFR-COM-05, TD-001)

## 3. Verification

- [x] 3.1 Document the lifecycle and retrieval behaviour in `docs/ticketing.md`. Run purchase, catalogue, retrieval and contract regressions and strict OpenSpec validation. (Refs: FR-TKT-06, FR-TKT-07, NFR-SEC-01, NFR-COM-05, NFR-DAT-03, TD-001, TD-002)
- [x] 3.2 Record commands, exit codes, Web review and AI-assisted rework in `review.md`, with a PASS or DEFERRED verdict for each claim and a reason and follow-up for any deferral. (Refs: FR-TKT-06, FR-TKT-07, NFR-SEC-01, NFR-COM-05, NFR-DAT-03)
