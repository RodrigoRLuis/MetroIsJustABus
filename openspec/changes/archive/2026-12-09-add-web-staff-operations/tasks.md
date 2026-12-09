# Tasks: Staff Operation Screens

## 1. API clients and time conversion

- [x] 1.1 Add the staff disruption operations to `CoreAdminClient`: list with filters and cursor, read, preview, register with an `Idempotency-Key`, update, resolve and withdraw. Add `listTripsInRange` to `CoreNetworkClient`, reading at most five pages. Verify with `test_fr_dis_01_admin_client_sends_disruption_bodies_and_key` in `web/src/api/coreAdmin.test.ts`. No contract change. (Refs: FR-DIS-01, FR-DIS-02, FR-HIS-02, NFR-SEC-01, NFR-COM-05, TD-001, TD-002, TD-006)
- [x] 1.2 Add `TicketingAdminClient` (`web/src/api/ticketingAdmin.ts`) for the staff ticket type, ticket, validation and occupancy operations of `ticketing-v1.yaml`, with `isNotServedYet` for planned routes. Verify with `test_fr_tkt_10_ticketing_admin_client_sends_staff_token_and_filters` and `test_fr_tkt_10_route_not_served_yet_is_told_apart` in `web/src/api/ticketingAdmin.test.ts`. (Refs: FR-TKT-01, FR-TKT-10, FR-VAL-09, FR-OCC-04, NFR-SEC-01, TD-001, TD-003)
- [x] 1.3 Add `lisbonLocalToUtc`, `utcToLisbonLocal` and `lisbonDayRange` to `web/src/format/time.ts`. Verify with `test_nfr_dat_03_lisbon_local_time_to_utc`. (Refs: NFR-DAT-03, TD-004)

## 2. Staff area

- [x] 2.1 Add the six screens to the staff routes and menu, give the staff context the Ticketing client, and add paged lists, per-draft idempotency keys and the "not available yet" message to the shared staff helpers. Verify with `test_fr_acc_04_operation_screens_need_staff_role`. (Refs: FR-ACC-04, NFR-SEC-01, NFR-USA-01, NFR-USA-04, TD-001, TD-002, TD-003, TD-007)
- [x] 2.2 Add the disruption list and registration screen. Verify with `test_fr_dis_02_staff_list_resolved_disruptions_with_paging`, `test_fr_dis_02_disruption_list_down_offers_retry`, `test_fr_dis_01_staff_register_line_cancellation_after_preview`, `test_fr_dis_01_form_asks_for_type_scope`, `test_fr_dis_01_disruption_rules_checked_before_sending`, `test_nfr_dat_03_disruption_window_on_dst_day`, `test_nfr_com_06_unconfirmed_registration_resent_with_same_key`, `test_fr_dis_01_invalid_scope_keeps_input` and `test_nfr_sec_01_core_403_on_registration_shows_access_notice`. (Refs: FR-DIS-01, FR-DIS-02, NFR-DAT-03, NFR-COM-05, NFR-COM-06, TD-002, TD-004, TD-005, TD-007)
- [x] 2.3 Add the disruption screen with update, resolution and withdrawal. Verify with `test_fr_dis_02_staff_extend_and_resolve_disruption`, `test_fr_dis_02_closed_disruption_reloads`, `test_nfr_com_06_disruption_concurrent_change_offers_retry` and `test_nfr_sec_01_disruption_update_401_expires_session`. (Refs: FR-DIS-02, NFR-COM-05, NFR-COM-06, TD-002, TD-004)
- [x] 2.4 Add the ticket type screen, with creation, revisions, deactivation, reactivation and the public catalogue as fallback. Verify with `test_fr_tkt_01_staff_create_ticket_type_in_cents_with_key`, `test_fr_tkt_09_new_revision_keeps_issued_tickets`, `test_fr_tkt_10_staff_reactivate_inactive_type`, `test_fr_tkt_01_ticket_type_rules_checked_before_sending`, `test_nfr_com_06_unconfirmed_ticket_type_creation_resent_with_same_key` and `test_nfr_avl_03_staff_type_list_not_served_falls_back`. (Refs: FR-TKT-01, FR-TKT-09, FR-TKT-10, NFR-COM-06, NFR-AVL-03, TD-002, TD-003)
- [x] 2.5 Add the ticket screen with search and lookup. Verify with `test_fr_tkt_10_staff_search_tickets_in_period`, `test_fr_tkt_10_staff_look_up_ticket`, `test_nfr_avl_03_ticket_consultation_not_served` and `test_nfr_sec_01_ticketing_403_shows_access_notice`. (Refs: FR-TKT-10, NFR-DAT-03, NFR-AVL-03, TD-003, TD-004, TD-007)
- [x] 2.6 Add the validation screen. Verify with `test_fr_val_09_staff_filter_validations_with_totals`, `test_fr_val_09_load_more_keeps_filters`, `test_nfr_com_05_validation_read_down_offers_retry` and `test_nfr_sec_01_ticketing_401_expires_session`. (Refs: FR-VAL-09, NFR-COM-05, NFR-DAT-03, TD-004, TD-007)
- [x] 2.7 Add the occupancy screen. Verify with `test_fr_occ_04_staff_consult_trip_occupancy`, `test_nfr_avl_03_occupancy_down_keeps_trip_list` and `test_nfr_sec_01_occupancy_403_shows_access_notice`. (Refs: FR-OCC-04, NFR-AVL-03, NFR-DAT-03)
- [x] 2.8 Add the past activity screen. Verify with `test_fr_his_02_staff_consult_week_of_activity`, `test_nfr_dat_03_activity_period_across_clock_change`, `test_nfr_avl_03_activity_validation_section_fails_alone`, `test_fr_his_02_period_rules_checked_before_sending` and `test_fr_his_02_trip_page_cap_noted`. (Refs: FR-HIS-02, NFR-AVL-03, NFR-COM-05, NFR-DAT-03, TD-004, TD-006)

## 3. Verification and review evidence

- [x] 3.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`. Check with a mutation run that the new tests detect a missed "not served" answer, a key per send, a keyed create that cannot be resent, a wrong DST conversion, a wrong period limit, a full validation page for totals, an unchanged field sent in an update, a lookup shown without the service, and a wrong price in cents. Run `openspec validate add-web-staff-operations --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] 3.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #61 (second part) on `feat/add-web-staff-operations`, after the first part merges. It needs green CI, a teammate's approval, and reviews from the core owner (disruptions) and the Ticketing owner (ticket types, tickets, validations, occupancy).
- When Ticketing serves #90 and #125, check the ticket type and ticket screens against the deployed service. No Web change is expected.
- Archive `add-web-staff-operations` as the last commit of the implementation PR, once a human asks.
