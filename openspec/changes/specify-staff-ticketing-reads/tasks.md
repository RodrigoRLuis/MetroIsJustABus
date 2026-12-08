# Tasks

## 1. Ticketing v1 staff reads

- [x] 1.1 Specify staff ticket search and detail, with filters, stable cursor pagination, UTC purchase bounds and error responses. Verify the schemas and examples with `test_fr_tkt_10_staff_ticket_consultation_contract`, `test_nfr_dat_03_staff_ticket_purchase_period_examples` and `test_nfr_com_03_ticketing_examples`. (Refs: FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03, TD-001, TD-003)
- [x] 1.2 Specify the staff catalogue listing with inactive types and a shape for records without a published revision. Verify with `test_fr_tkt_10_staff_catalogue_includes_inactive_types` and `test_fr_acc_04_staff_ticket_contract_rejects_passengers`. Check staff-only declarations on all three operations. (Refs: FR-TKT-01, FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, TD-002, TD-003)

## 2. Verification

- [x] 2.1 Write `review.md` with contract checks and the runtime and Web review follow-ups. (Refs: FR-TKT-10, FR-ACC-04, NFR-COM-03)
