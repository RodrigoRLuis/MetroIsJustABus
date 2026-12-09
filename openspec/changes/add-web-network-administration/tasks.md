# Tasks: Staff Network and Schedule Screens

## 1. Core admin API client

- [x] 1.1 Add `CoreAdminClient` (`web/src/api/coreAdmin.ts`) with the stop-v2, line-v2 and schedule-summary-v2 types and one method per staff operation for stops, lines, schedules and trip capacity in `contracts/openapi/core-v1.yaml`. Every call sends the staff token. Writes get 10 s and no automatic retry. Verify with `test_fr_net_01_admin_client_sends_staff_token_and_bodies` and `test_nfr_com_05_staff_write_times_out_after_10_s_without_retry` in `web/src/api/coreAdmin.test.ts`. No contract change. (Refs: FR-NET-01, FR-NET-02, FR-NET-03, FR-NET-04, FR-OCC-01, NFR-SEC-01, NFR-COM-05, TD-002)

## 2. Staff screens

- [x] 2.1 Replace the `/staff` placeholder with the staff menu and routes (`web/src/staff/`), shown to the staff role only, with `401` ending the session and `403` showing the access notice. Verify with `test_fr_acc_04_staff_screens_need_staff_role`, `test_nfr_sec_01_staff_401_expires_session` and `test_nfr_sec_01_staff_403_shows_access_notice` in `web/src/staff/staff.test.tsx`. (Refs: FR-ACC-04, NFR-SEC-01, NFR-USA-01, NFR-USA-04, TD-001)
- [x] 2.2 Add the stops screen: list with status, create, edit an active stop, deactivate after confirming. Verify with `test_fr_net_01_staff_create_and_edit_stop`, `test_fr_net_01_stop_in_use_stays_active` and `test_fr_net_01_deactivated_stop_read_only`. (Refs: FR-NET-01, FR-NET-05, TD-003, TD-004)
- [x] 2.3 Add the lines screen: list with status, create and edit with the stop sequence editor and its rules, a read-only code, confirmation of a revisited stop, deactivate after confirming. Verify with `test_fr_net_02_staff_create_line_with_stops`, `test_fr_net_05_line_stop_rules_checked_before_sending`, `test_fr_net_02_revisited_stop_needs_confirmation`, `test_fr_net_02_line_code_taken_keeps_input`, `test_fr_net_02_edit_line_keeps_code_read_only` and `test_fr_net_02_line_in_use_stays_active`. (Refs: FR-NET-02, FR-NET-05, TD-003, TD-004)
- [x] 2.4 Add the schedules screens: list per line, create a draft with its rules, show a schedule with its computed stop times, publish and withdraw after confirming. Verify with `test_fr_net_03_staff_create_draft_schedule`, `test_fr_net_04_schedule_rules_checked_before_sending`, `test_nfr_dat_03_schedule_stop_time_past_midnight`, `test_fr_net_04_publish_conflict_keeps_draft` and `test_fr_net_04_withdraw_schedule`. (Refs: FR-NET-03, FR-NET-04, FR-NET-05, NFR-DAT-03, TD-004, TD-005)
- [x] 2.5 Add the trips screen: a line's trips for a service day in Lisbon time, with a capacity change for scheduled trips that have not started. Verify with `test_fr_occ_01_staff_change_capacity_of_trip_to_come`, `test_fr_occ_01_started_or_cancelled_trip_read_only`, `test_fr_occ_01_trip_started_meanwhile_reloads` and `test_nfr_dat_03_trip_times_on_dst_day`. (Refs: FR-OCC-01, NFR-DAT-03, TD-005)
- [x] 2.6 Report unconfirmed writes and conflicts as in TD-002, with the reload and the manual retry. Verify with `test_nfr_com_05_unconfirmed_write_reports_and_reloads`, `test_nfr_com_06_concurrent_change_offers_retry` and `test_nfr_com_06_unconfirmed_create_not_resent`. (Refs: NFR-COM-05, NFR-COM-06, NFR-AVL-03, TD-002)

## 3. Verification and review evidence

- [x] 3.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`. Check with a mutation run that the new tests detect broken role gating, stop sequence rules, the start-of-trip rule and write retries. Run `openspec validate add-web-network-administration --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] 3.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #61 (first part) on `feat/add-web-network-administration`, with green CI, a teammate's approval and the core owner's review of the contract use.
- Disruptions, ticket types, ticket and validation consultation, occupancy and past activity follow in later changes on #61, after #116 and #126 merge.
- Archive `add-web-network-administration` as the last commit of the implementation PR, once a human asks.
