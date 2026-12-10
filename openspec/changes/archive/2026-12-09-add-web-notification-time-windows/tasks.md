# Tasks

## 1. Client

- [x] 1.1 Add `TimeWindow`, `DAYS`, `getTimeWindows` and `replaceTimeWindows` to `NotificationClient`. The write uses `NOTIFICATION_WRITE_TIMEOUT_MS` and no automatic retry. Verify with `test_fr_sub_04_client_reads_and_replaces_time_windows` and `test_nfr_com_05_windows_save_times_out_after_1_s_without_retry` in `web/src/api/notification.test.ts`. No contract change. (Refs: FR-SUB-04, NFR-COM-03, NFR-COM-05, TD-005)

## 2. Screen

- [x] 2.1 Add the windows section to the subscriptions screen: read, draft, add, change, remove and save the whole list, with days in the contract's order. Verify with `test_fr_sub_04_no_windows_means_any_time`, `test_fr_sub_04_window_added_and_saved`, `test_fr_sub_04_unsaved_note_only_after_a_change` and `test_fr_sub_04_windows_changed_and_removed`. (Refs: FR-SUB-04, NFR-USA-04, TD-001, TD-002)
- [x] 2.2 Explain windows past midnight and whole-day windows, and send times as typed. Verify with `test_fr_sub_04_window_past_midnight_and_whole_day` and `test_nfr_dat_03_window_times_sent_as_wall_clock`. (Refs: FR-SUB-04, NFR-DAT-03, TD-004)
- [x] 2.3 Check the rules before sending and handle `400 VALIDATION_ERROR`. Verify with `test_fr_sub_04_window_rules_checked_before_sending`, `test_fr_sub_04_at_most_ten_windows`, `test_nfr_sec_08_refused_windows_keep_input` and `test_fr_sub_04_edit_clears_previous_save_error`. (Refs: FR-SUB-04, NFR-SEC-08, TD-003)
- [x] 2.4 Handle failures, saving in progress and access. Verify with `test_nfr_avl_03_windows_unavailable_keeps_subscriptions`, `test_nfr_com_06_failed_windows_save_repeats_same_body`, `test_fr_sub_04_windows_disabled_while_saving` and `test_nfr_sec_01_windows_read_401_keeps_session_save_401_expires`. The visitor and staff case is covered by the existing `test_nfr_sec_01_subscriptions_screen_visitor_and_staff`, extended to the windows read. (Refs: FR-SUB-04, NFR-SEC-01, NFR-COM-05, NFR-COM-06, NFR-AVL-03, TD-005)
- [x] 2.5 Add the `en` and `pt` texts and the styles. Verify with `npm run lint`, `npm run build`, `test_nfr_usa_04_language_switching` and `test_nfr_usa_04_window_sentences_in_portuguese`. (Refs: NFR-USA-01, NFR-USA-03, NFR-USA-04)

## 3. Verification

- [x] 3.1 Run the web tests, lint, build and `openspec validate --strict`, and check by mutation that the new tests catch broken logic. (Refs: NFR-TST-01, NFR-TST-06, NFR-TST-07, NFR-TST-09)
- [x] 3.2 Write `review.md` with a PASS or DEFERRED verdict for each claim. (Refs: FR-SUB-04, NFR-TST-09)
