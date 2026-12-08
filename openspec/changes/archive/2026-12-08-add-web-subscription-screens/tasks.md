# Tasks: Passenger Web App Subscription and Notification Screens

## 1. Notification API client

- [x] 1.1 Add `put` to `BackendClient` and `NotificationClient` (`web/src/api/notification.ts`) with the schema types and one method per passenger operation of `contracts/openapi/notification-v1.yaml`: reads on the consultation profile, writes at 1 s with no automatic retry, every call with the token. Verify with `test_fr_sub_01_subscribe_sends_token_and_target_only`, `test_nfr_com_05_writes_time_out_after_1_s_without_retry`, `test_fr_sub_03_preferences_put_replaces_set` and `test_fr_not_06_notifications_page_with_limit_and_cursor` in `web/src/api/notification.test.ts`. No contract change. (Refs: FR-SUB-01, FR-SUB-02, FR-SUB-03, FR-NOT-06, NFR-COM-05, NFR-COM-06, TD-001)

## 2. Following lines, stops and trips

- [x] 2.1 Add `SubscriptionsProvider` and `FollowControl` (`web/src/notifications/`) with the outcome table of TD-002, and place the control on the line, stop and trip screens. Make `AuthProvider` ignore an account answer that arrives after the session ended. Verify with `test_fr_sub_01_passenger_follows_line_from_line_screen`, `test_fr_sub_01_follow_stop_and_trip_targets`, `test_fr_sub_02_pause_resume_and_stop_following_from_control`, `test_nfr_com_06_already_subscribed_reloads_and_shows_followed`, `test_fr_sub_01_limit_reached_message`, `test_nfr_avl_01_notification_down_keeps_line_screen_working`, `test_nfr_sec_01_visitor_and_staff_see_no_follow_control` and `test_nfr_sec_01_action_401_expires_session_with_notice` in `web/src/notifications/follow.test.tsx`. (Refs: FR-SUB-01, FR-SUB-02, NFR-AVL-01, NFR-SEC-01, NFR-COM-06, TD-002)

## 3. Subscriptions and preferences screen

- [x] 3.1 Replace the `/subscriptions` placeholder with `SubscriptionsPage`: the list named from core, with pause, resume and remove. Verify with `test_fr_sub_02_subscriptions_listed_with_names_and_state`, `test_fr_sub_02_pause_resume_remove_from_list`, `test_fr_sub_02_removed_elsewhere_reloads_list`, `test_fr_sub_02_core_unavailable_keeps_subscriptions_manageable`, `test_fr_sub_02_no_subscriptions` and `test_nfr_sec_01_subscriptions_screen_visitor_and_staff` in `web/src/notifications/subscriptions.test.tsx`. (Refs: FR-SUB-02, NFR-SEC-01, NFR-AVL-01, TD-002)
- [x] 3.2 Add the preferences section. Verify with `test_fr_sub_03_preferences_saved`, `test_fr_sub_03_empty_preferences_warns`, `test_fr_sub_03_preferences_unavailable_keeps_subscriptions` and `test_fr_sub_03_failed_save_can_be_repeated`. (Refs: FR-SUB-03, NFR-USA-04, TD-005)

## 4. Notification history

- [x] 4.1 Add `NotificationsPage` at `/notifications` with the navigation link, the sentence and details of TD-003 and the paging of TD-004. Verify with `test_fr_not_06_history_listed_with_sentence_details_and_times`, `test_fr_not_02_snapshot_details_per_change_type`, `test_nfr_dat_03_trip_notification_past_midnight`, `test_fr_not_02_unknown_change_type_generic_sentence`, `test_fr_not_06_older_pages_appended`, `test_fr_not_06_empty_history`, `test_nfr_avl_01_history_unavailable_keeps_shown_pages` and `test_nfr_sec_01_history_visitor_staff_and_read_401` in `web/src/notifications/history.test.tsx`. (Refs: FR-NOT-02, FR-NOT-06, NFR-DAT-03, NFR-SEC-01, NFR-AVL-01, TD-003, TD-004)

## 5. Verification and review evidence

- [x] 5.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect broken targets, tokens, write timeouts, duplicate handling, paging and sentence selection, and run `openspec validate add-web-subscription-screens --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] 5.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## 6. Notification owner's review of PR #118

- [x] 6.1 Show the "session expired" notice with a sign-in link in the follow control after a `401` to the passenger's action, and keep the session on a `401` to a read, which shows "could not confirm your sign-in" with Retry. Verify with `test_nfr_sec_01_action_401_expires_session_with_notice`, `test_nfr_avl_01_subscriptions_read_401_keeps_session`, `test_nfr_sec_01_preferences_read_401_keeps_session_save_401_expires` and `test_nfr_sec_01_history_visitor_staff_and_read_401`. (Refs: NFR-SEC-01, NFR-AVL-01, TD-002)
- [x] 6.2 Show a withdrawn trip, or one whose last stop's expected time has passed, as "No longer in service", and a cancelled one with its status. Verify with `test_fr_sub_02_trip_cancelled_withdrawn_or_run`. (Refs: FR-SUB-02, TD-002)
- [x] 6.3 Offer Retry after a failed subscribe, pause, resume or remove, with the action shared by the follow control and the list (`useSubscriptionAction`, `SubscriptionActions`). Verify with `test_nfr_avl_01_failed_follow_can_be_retried` and `test_nfr_avl_01_failed_pause_can_be_retried`. (Refs: NFR-AVL-01, NFR-COM-06, TD-002)
- [x] 6.4 Disable the preferences while a save is in progress. Verify with `test_fr_sub_03_checkboxes_disabled_while_saving`. (Refs: FR-SUB-03, TD-005)
- [x] 6.5 Leave out snapshot times that are not valid dates, and align the incomplete-snapshot scenario with TD-003. Verify with `test_fr_not_02_invalid_snapshot_time_keeps_screen` and `test_fr_not_02_unknown_change_type_generic_sentence`. (Refs: FR-NOT-02, TD-003)
- [x] 6.6 Show the disruption highlight on followed items, and cover the past-midnight trip time in the list and the daylight-saving change in the history. Verify with `test_fr_sub_02_disruption_highlight_in_list`, `test_nfr_dat_03_followed_trip_past_midnight` and `test_nfr_dat_03_times_across_dst_change`. (Refs: FR-SUB-02, NFR-DAT-03)
- [x] 6.7 Use "subscription" in the spec text, with "Follow" as the user-interface label (TD-002), and share one `toApiError` from `web/src/api/client.ts`. Covered by the existing tests and the type check. (Refs: NFR-TST-05)

## 7. Review evidence after the review

- [x] 7.1 Run the checks of task 5.1 again with the review fixes, and update `review.md` with a verdict for each new claim from fresh command output. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #60 on `feat/add-web-subscription-screens`, with green CI, a teammate's approval and the Notification owner's review of the contract use.
- Archive `add-web-subscription-screens` as the last commit of the implementation PR, once a human asks.
