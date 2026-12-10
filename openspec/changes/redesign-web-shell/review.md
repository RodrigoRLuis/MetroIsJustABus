# Implementation Review

Evidence from 2026-12-10 on `feat/redesign-web-shell`, from `main` at `0e58677`. The branch includes notification's read state (#164, PR #172) and the end-to-end suite (#62, PR #160). The web commands ran in `web/` with Node.js 26.14.0 on Windows. CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 27 files, 258 tests passed, 32 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| NFR-USA-01, TD-001: the primary navigation holds Lines & Stops, Disruptions and Tickets only. The app name links home and is the current page there. There is no Home link and no area badge (`test_nfr_usa_01_top_bar_and_primary_navigation`) | `npm test` | 0 | PASS |
| FR-ACC-04: visitors and passengers have no way into the staff area and see the access notice; staff reach it from the account menu (`test_fr_acc_04_staff_route_gating`) | `npm test` | 0 | PASS |
| FR-ACC-02, FR-ACC-03, TD-002: visitors get Sign in. A passenger's menu has Settings, Subscriptions, the theme choice and Sign out; a staff member's has Settings and Staff operations. A choice navigates and closes the menu, and Sign out ends the session (`test_fr_acc_02_visitor_sees_sign_in`, `test_fr_acc_03_passenger_account_menu`, `test_fr_acc_02_staff_account_menu`) | `npm test` | 0 | PASS |
| NFR-USA-03, TD-002: Escape closes the menu and returns the focus to the avatar. A press outside closes it, a press inside does not, and the closed panel is hidden (`test_nfr_usa_03_account_menu_keyboard_and_outside_press`) | `npm test` | 0 | PASS |
| TD-002: initials of the first two words, by whole characters, else the email's first letter (`test_fr_acc_03_avatar_initials`) | `npm test` | 0 | PASS |
| FR-NOT-02, TD-003: the bell shows the unread count with the passenger's token, is named "Notifications, 3 unread notifications", shows "9+" above nine, is singular for one, and has no badge at zero (`test_fr_not_02_bell_shows_unread_count`, `test_fr_not_02_badge_caps_and_hides`, `test_fr_not_02_badge_text_caps_at_nine`) | `npm test` | 0 | PASS |
| FR-NOT-02, TD-003: the count is read again on window focus, at 60 s and not at 59.999 s, never while the tab is hidden, and at once when it becomes visible (`test_fr_not_02_count_refreshed_on_focus_and_every_minute`) | `npm test` | 0 | PASS |
| NFR-AVL-03, NFR-SEC-01: a `503` hides the badge and leaves the bell, the session and the screen working. A `401` ends the session. Visitors and staff never read the count (`test_nfr_avl_03_badge_hidden_when_notification_down`, `test_nfr_sec_01_badge_401_ends_session`, `test_fr_not_02_no_bell_for_visitor_or_staff`) | `npm test` | 0 | PASS |
| FR-NOT-06, TD-004: opening the history sends `{up_to}` with the newest `delivered_at` once, and the badge takes the answer. Refresh marks again, older pages do not, and an empty history marks nothing. Unread items carry an "Unread" tag and edge for the visit (`test_fr_not_06_opening_history_marks_read`, `test_fr_not_06_older_pages_appended`, `test_fr_not_06_empty_history_marks_nothing`, `test_fr_not_06_unread_highlighted`) | `npm test` | 0 | PASS |
| NFR-COM-05, NFR-SEC-01, TD-004: a failed marking (`503` or network) keeps the list and the badge, shows no error, and is sent once. The client call times out at 1 s without a retry. A `401` ends the session (`test_nfr_com_05_mark_read_failure_keeps_list`, `test_nfr_com_05_mark_read_times_out_after_1_s_without_retry`, `test_nfr_sec_01_mark_read_401_ends_session`, `test_fr_not_06_unread_count_and_mark_read_requests`) | `npm test` | 0 | PASS |
| FR-INF-07, FR-TKT-06, FR-SUB-02, TD-006: the home page shows the quick actions and up to three current disruptions, active first. A passenger also sees usable tickets (journeys left, window not ended) and active followed lines named from core. Staff and visitors read no passenger data (`test_fr_inf_07_home_shows_quick_actions_and_disruptions`, `test_fr_tkt_06_home_shows_passenger_tickets_and_lines`, `test_fr_tkt_06_home_ticket_and_disruption_selection`, `test_fr_acc_02_staff_home_reads_no_passenger_data`) | `npm test` | 0 | PASS |
| NFR-AVL-03, TD-006: ticketing down fails only the tickets block, with its correlation id and Retry. Core and notification down fail only their blocks (`test_nfr_avl_03_home_blocks_fail_on_their_own`, `test_nfr_avl_03_home_core_and_notification_down`) | `npm test` | 0 | PASS |
| NFR-AVL-03, TD-007: the System status screen, linked from the footer, shows each backend with the error code and correlation id of the one down. Check again reads every health endpoint again. The shell reads no health and shows no banner (`test_nfr_avl_03_status_screen_shows_backend_health`, `test_nfr_avl_03_no_shell_banner`); the staff area links it (`test_fr_acc_02_staff_account_menu`) | `npm test` | 0 | PASS |
| NFR-USA-03, TD-005: every text pair is at least 4.5:1 and every input edge and focus ring at least 3:1, in both themes, and no rule outside the token blocks names a colour (`test_nfr_usa_03_palette_meets_aa_in_both_themes`, `test_nfr_usa_03_no_colour_outside_the_tokens`) | `npm test` | 0 | PASS |
| NFR-USA-03, TD-005: the theme follows the system by default and its changes. A choice is stored and wins over the system after a reload, an unknown or unreadable value falls back to the system, and `theme-init.js` runs in `<head>` before the app (`test_nfr_usa_03_theme_follows_system_by_default`, `test_nfr_usa_03_theme_choice_kept`, `test_nfr_usa_03_theme_follows_system_changes`, `test_nfr_usa_03_theme_applied_before_first_paint`) | `npm test` | 0 | PASS |
| NFR-USA-04: every new text exists in Portuguese, and the footer's language switch changes the shell, the home page and the status link (`test_nfr_usa_04_language_switching`, type check of `pt.ts` against `en.ts`) | `npm test`, `npm run lint` | 0 | PASS |
| NFR-TST-05: type check of `src/` and `e2e/`, and production build; `dist/` holds `theme-init.js` | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 34 mutations, all killed (the list is under AI-assisted rework) | one text replacement per mutation, then `npx vitest run` on the shell, notifications, home, theme, App, notification client and i18n tests | 0 | PASS |
| Spec deltas and all specs are valid | `openspec validate redesign-web-shell --strict`, `openspec validate --all --strict` (17 passed) | 0 | PASS |
| The client matches the merged contract: `GET /api/v1/notifications/unread-count` answers `{unread}`, `POST /api/v1/notifications/read` takes `{up_to}` and answers `{unread}`, and notifications carry `read_at` | review of `contracts/openapi/notification-v1.yaml` against `web/src/api/notification.ts` | — | PASS |
| NFR-USA-03, NFR-USA-01, TD-005 on the real stack. Web was rebuilt from this branch and only its container restarted; the rest of the local stack was unchanged. In Chromium at Pixel 7 and 1280×800, in light and dark schemes, a throwaway passenger was used. Results: (1) axe found no WCAG 2.1 A/AA violation on `/`, `/lines`, `/disruptions`, `/tickets`, `/account`, `/status` as a visitor, nor on the passenger's home, open account menu and notifications; (2) no screen overflowed horizontally; (3) with the app's JavaScript blocked, `theme-init.js` set the theme from the system and a stored Light won over a dark system; (4) Escape closed the menu and focused the avatar; (5) the app read the unread count and the history. Screenshots of the home page, menu and status screen in both themes were reviewed | a Playwright script against `http://localhost:8080` (local Docker stack) | 0 | PASS |
| NFR-USA-03, TD-009: the end-to-end journeys, axe checks in both themes, and the smoke follow the new navigation | `npx playwright test --project=journeys` in the PR's CI job Container Build & Development Deployment, run 48603432515 on `875ffdb`; `npm run lint` (type-checks `e2e/`) | 0 | PASS: 13 passed in 42.1 s, including `test_nfr_usa_03_visitor_screens_pass_axe`, `test_nfr_usa_03_passenger_screens_pass_axe` and `test_nfr_usa_03_staff_screens_pass_axe` in light and dark. Read from the CI log after Daniel's review of PR #179. |
| FR-NOT-02 on the real stack: a badge with a real unread count, and marking read clearing it | — | — | DEFERRED: needs a staff-registered disruption, so not run locally. The passenger journey now asserts it: after a followed line's disruption, the bell is named "Notifications, N unread notification(s)" (page reloaded until delivered), and after opening the notifications screen it is named "Notifications" again. Follow-up: the next CI run of this PR, which runs that journey. |
| Merged with `main` at `6618ded` (#161, #166, #177, #180): the staff menu keeps #161's Audit trail and this change's System status entries; type check, unit tests (28 files, 271 tests), build and `openspec validate --all --strict` (18 passed) | `npm run lint`, `npm test`, `npm run build`, `openspec validate --all --strict` | 0 | PASS |
| NFR-USA-03, TD-005: the colour-token test ignores CSS comments, so #161's comment naming issue "#145" is not read as a colour, and a literal `#ccc` in a rule after the token blocks still fails it (`test_nfr_usa_03_no_colour_outside_the_tokens`) | `npx vitest run src/theme/palette.test.ts`, then with `#ccc` put in `.snapshot` | 0, then 1 | PASS |
| NFR-USA-03, TD-002: Escape closes the account menu and returns the focus to the avatar only when the focus was inside the menu; with the focus elsewhere it stays there. Returning the focus unconditionally fails the test (`test_nfr_usa_03_account_menu_keyboard_and_outside_press`) | `npx vitest run src/shell/shell.test.tsx`, then with the condition removed | 0, then 1 | PASS |
| NFR-USA-03: `/staff/audit` (from #161) is checked by axe in both themes, waiting for its entries so the snapshot box is included (`test_nfr_usa_03_staff_screens_pass_axe`) | `npm run lint` (type-checks `e2e/`) | 0 | DEFERRED: the journeys need the staff password, so they were not run here. Follow-up: the next CI run of this PR. |

## AI-assisted rework

- **Mutation run.** The first run left one of 34 mutants alive: marking read on older pages as well. The older-pages test now checks that only the first page marks, and the mutant is killed. The 34 mutants were:
  - initials of three words, and initials split into UTF-16 halves;
  - the badge capped at 10, and shown at zero;
  - reads while hidden, polling every 30 s, no read on focus;
  - a badge `401` that keeps the session, and a failed read that keeps the badge;
  - counting for staff;
  - marking up to the oldest item, marking on older pages, the answer not given to the badge;
  - a mark-read `401` that keeps the session, and no unread highlight;
  - Escape without focus, an outside press ignored, Subscriptions for staff, a choice that keeps the menu open;
  - `theme-init.js` ignoring the stored choice, and a stored Light losing to the system;
  - the choice not stored, system changes ignored, an unknown stored value accepted;
  - a light link colour, input edge and focus ring that fail contrast, and a dark muted text that fails;
  - planned disruptions before active ones, and a ticket usable at its `valid_until`;
  - staff reading tickets on the home page, and Check again reading nothing;
  - mark-read without the write timeout;
  - a literal colour in a rule.
- **Real-stack findings:**
  - axe reported `label-content-name-mismatch` on the avatar, on every screen: the visible initials were not part of its `aria-label`. The initials are now hidden from assistive technology like an avatar image, and the button is named by visually hidden text (design TD-002).
  - The screenshots showed the status rows' text against their edge, because the shared list padding overrode them, and Sign out indented more than the other menu items. Both were fixed and checked again.
- **Contrast fixes before any test:**
  - the issue's `--border` (1.5:1) cannot mark an input's edge, so inputs use a new `--input-border`;
  - yellow cannot be the focus ring on white (1.7:1), so light mode uses near-black;
  - the active navigation item gets an on-brand underline, because its fill is 1.6:1 against the light bar.

  All three are in design TD-005.
- **Home tickets.** A ticket ticketing still reports as `issued` after its window ended would have shown as usable. The block now also checks `valid_until` against the injected clock.
- **Dockerfile.** `web/Dockerfile` copied only `src/` and `index.html`, so the image would have answered `/theme-init.js` with `index.html`. It now copies `web/public/`.
- **Node 26 test environment.** Node 26 defines a global `localStorage` that hides jsdom's. The theme tests install an in-memory storage, which behaves the same on CI's Node 20.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests. The human reviewer decides on:
  - a `401` from the badge ending the session, as the issue asks, unlike the subscriptions list (TD-003);
  - the badge taking the mark-read answer rather than 0 (TD-004);
  - no Subscriptions in the staff menu (TD-002);
  - naming the avatar by hidden text (TD-002);
  - the three tokens added to the issue's palette (TD-005).
- **Review of PR #179 (Claude Code GitHub Action, started by Daniel):**
  - Merging `main` conflicted only in the staff menu, where #161 added Audit trail; both entries are kept. The merged result then failed `test_nfr_usa_03_no_colour_outside_the_tokens`: #161's CSS comment "(#145)" matched the hex-colour pattern. The test now strips comments first, and still fails on a real literal colour.
  - The design text was brought in line with the code: TD-003 now describes the bell's `aria-label` rather than hidden text, and TD-005 lists `--danger-solid`, `--on-danger`, `--on-badge` and `--shadow` with their reasons. TD-004 now explains why the notifications screen has two `401` rules.
  - Follow-ups taken from the review: the Escape focus fix, `/staff/audit` in the axe journey, and the badge assertions in the passenger journey. The commit-footer point applies to the squash commit.
