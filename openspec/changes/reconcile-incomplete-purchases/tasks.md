# Tasks

## 1. Contract

- [x] 1.1 Describe `PURCHASE_RECONCILIATION_REQUIRED` and `PURCHASE_CANCELLED` in the OpenAPI contract and verify both examples in `test_fr_tkt_05_purchase_reconciliation_contract`. (Refs: FR-TKT-05, NFR-COM-06, TD-002)

## 2. Ticketing

- [x] 2.1 Implement the operator command, additive cancellation table and stable replay outcomes. Verify manual recovery, account isolation, refusal with a ticket or without payment confirmation, repeated and concurrent cancellation, and rollback with PostgreSQL tests. (Refs: FR-TKT-05, NFR-COM-06, NFR-REL-01, TD-001, TD-002)

## 3. Web and validation

- [x] 3.1 Show distinct purchase feedback for required reconciliation and cancellation. Verify unresolved and temporary failures preserve the same key and cancellation allows a new intent in `test_fr_tkt_05_reconcile_purchase_and_start_a_new_intent`. (Refs: FR-TKT-05, NFR-COM-06, TD-002)
- [x] 3.2 Document the operator procedure and rollback, then record PASS or DEFERRED per claim in `review.md` with verification commands and follow-ups. (Refs: FR-TKT-05, NFR-COM-06, NFR-REL-01, TD-001, TD-002)
