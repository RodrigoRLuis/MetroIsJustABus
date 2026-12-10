# Tasks: Redesign the Web App Shell and Home Page

## 1. Colours and themes

- [x] 1.1 Move every colour in `web/src/styles.css` to light and dark tokens (TD-005), add `ThemeProvider` (`web/src/theme/ThemeContext.tsx`) and `web/public/theme-init.js`, loaded in the `<head>` of `web/index.html` and copied into the image by `web/Dockerfile`. Verify with `test_nfr_usa_03_palette_meets_aa_in_both_themes` and `test_nfr_usa_03_no_colour_outside_the_tokens` in `web/src/theme/palette.test.ts`, and `test_nfr_usa_03_theme_follows_system_by_default`, `test_nfr_usa_03_theme_choice_kept`, `test_nfr_usa_03_theme_follows_system_changes` and `test_nfr_usa_03_theme_applied_before_first_paint` in `web/src/theme/theme.test.tsx`. (Refs: NFR-USA-03, TD-005)

## 2. Top bar, account menu and footer

- [x] 2.1 Replace the shell's header with the top bar, the primary navigation and the footer (`web/src/shell/`), and remove the area badge. Verify with `test_nfr_usa_01_top_bar_and_primary_navigation` and `test_fr_acc_04_staff_route_gating` in `web/src/App.test.tsx`, and `test_nfr_usa_04_language_switching` in `web/src/i18n/i18n.test.tsx`. (Refs: NFR-USA-01, NFR-USA-04, FR-ACC-04, TD-001, TD-008)
- [x] 2.2 Add the Sign in button, the avatar and the account menu as a disclosure. Verify with `test_fr_acc_02_visitor_sees_sign_in`, `test_fr_acc_03_passenger_account_menu`, `test_fr_acc_02_staff_account_menu`, `test_nfr_usa_03_account_menu_keyboard_and_outside_press`, `test_fr_acc_03_avatar_initials` and `test_fr_not_02_badge_text_caps_at_nine` in `web/src/shell/shell.test.tsx`. (Refs: FR-ACC-02, FR-ACC-03, NFR-USA-03, TD-002)

## 3. Unread badge and read state

- [x] 3.1 Add `read_at`, `getUnreadCount()` and `markReadUpTo()` to `NotificationClient` (`web/src/api/notification.ts`), against `contracts/openapi/notification-v1.yaml`. Verify with `test_fr_not_06_unread_count_and_mark_read_requests` and `test_nfr_com_05_mark_read_times_out_after_1_s_without_retry` in `web/src/api/notification.test.ts`. No contract change. (Refs: FR-NOT-06, NFR-COM-05, TD-003, TD-004)
- [x] 3.2 Add `UnreadNotificationsProvider` and the bell. Verify with `test_fr_not_02_bell_shows_unread_count`, `test_fr_not_02_badge_caps_and_hides`, `test_fr_not_02_count_refreshed_on_focus_and_every_minute`, `test_nfr_avl_03_badge_hidden_when_notification_down`, `test_nfr_sec_01_badge_401_ends_session` and `test_fr_not_02_no_bell_for_visitor_or_staff` in `web/src/notifications/unread.test.tsx`. (Refs: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05, NFR-AVL-03, TD-003)
- [x] 3.3 Highlight unread notifications and mark them read on the notifications screen. Verify with `test_fr_not_06_opening_history_marks_read`, `test_fr_not_06_empty_history_marks_nothing`, `test_fr_not_06_unread_highlighted`, `test_nfr_com_05_mark_read_failure_keeps_list` and `test_nfr_sec_01_mark_read_401_ends_session` in `web/src/notifications/history.test.tsx`. (Refs: FR-NOT-06, NFR-COM-05, NFR-COM-06, NFR-SEC-01, TD-004)

## 4. Home page and System status

- [x] 4.1 Add the home page (`web/src/pages/HomePage.tsx`). Verify with `test_fr_inf_07_home_shows_quick_actions_and_disruptions`, `test_fr_tkt_06_home_shows_passenger_tickets_and_lines`, `test_nfr_avl_03_home_blocks_fail_on_their_own`, `test_nfr_avl_03_home_core_and_notification_down`, `test_fr_acc_02_staff_home_reads_no_passenger_data` and `test_fr_tkt_06_home_ticket_and_disruption_selection` in `web/src/pages/HomePage.test.tsx`. (Refs: FR-INF-07, FR-TKT-06, FR-SUB-02, NFR-AVL-03, NFR-USA-02, TD-006)
- [x] 4.2 Add the System status screen at `/status`, link it from the footer and the staff area, and remove the banner and status card from the shell. Verify with `test_nfr_avl_03_status_screen_shows_backend_health` and `test_nfr_avl_03_no_shell_banner` in `web/src/App.test.tsx`. (Refs: NFR-AVL-03, TD-007)
- [x] 4.3 Add every new text to `en.ts` and `pt.ts`. Verify with the key check of `test_nfr_usa_04_language_switching` and `npm run lint`. (Refs: NFR-USA-04)

## 5. End-to-end tests

- [x] 5.1 Update the journeys, axe checks and production smoke in `web/e2e/` for the new navigation, both themes and `/status`. Verify with `npx playwright test --project=journeys` against a stack built from this branch (the PR's CI development deployment), including `test_nfr_usa_03_visitor_screens_pass_axe`, `test_nfr_usa_03_passenger_screens_pass_axe` and `test_nfr_usa_03_staff_screens_pass_axe`, and with `npm run lint`, which type-checks `e2e/`. (Refs: NFR-USA-03, NFR-USA-01, TD-009)

## 6. Verification and review evidence

- [x] 6.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect broken logic (menu closing, initials, badge cap and hiding, polling while hidden, mark-read target, theme fallback, contrast pairs), take phone and desktop screenshots of the main screens in both themes, and run `openspec validate redesign-web-shell --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 6.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the draft pull request for issue #162 on `feat/redesign-web-shell`, with green CI and a teammate's approval. No contract changes, so no other owner is needed.
- Archive `redesign-web-shell` as the last commit of the implementation PR, once a human asks.
