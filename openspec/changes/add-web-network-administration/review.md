# Implementation Review

Evidence from 2026-12-09 on `feat/add-web-network-administration`, branched from `main` at `5bf55da`. The web commands ran in `web/` with Node.js 26.14.0 on Windows; CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 18 files, 154 tests passed, 26 of them new in this change (2 in `web/src/api/coreAdmin.test.ts`, 24 in `web/src/staff/staff.test.tsx`).

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-NET-01 to FR-NET-04, FR-OCC-01, NFR-SEC-01: `CoreAdminClient` sends the staff token and the contract's method, path and body for each of the 14 staff operations; a line update never sends the code (`test_fr_net_01_admin_client_sends_staff_token_and_bodies`) | `npm test` | 0 | PASS |
| NFR-COM-05: a staff write waits 10 s and is sent once (`test_nfr_com_05_staff_write_times_out_after_10_s_without_retry`) | `npm test` | 0 | PASS |
| FR-ACC-04: staff see the menu, and every staff request carries the staff token; a passenger or a visitor sees the access notice and no staff request is sent (`test_fr_acc_04_staff_screens_need_staff_role`) | `npm test` | 0 | PASS |
| NFR-SEC-01: a `401` ends the session and asks to sign in again; a `403` shows the access notice (`test_nfr_sec_01_staff_401_expires_session`, `test_nfr_sec_01_staff_403_shows_access_notice`) | `npm test` | 0 | PASS |
| FR-NET-01: staff create a stop with a trimmed name and a position, and edit an active stop, sending only the changed fields; the list reloads (`test_fr_net_01_staff_create_and_edit_stop`) | `npm test` | 0 | PASS |
| FR-NET-01: `STOP_IN_USE` is explained after confirming, the stop stays active, and no resend is offered (`test_fr_net_01_stop_in_use_stays_active`); a deactivated stop is read-only (`test_fr_net_01_deactivated_stop_read_only`) | `npm test` | 0 | PASS |
| FR-NET-02: staff create a line with its ordered stops and travel minutes, and pick from active stops only (`test_fr_net_02_staff_create_line_with_stops`) | `npm test` | 0 | PASS |
| FR-NET-05: the form names each broken stop sequence rule and sends nothing; equal travel times and 1440 minutes are accepted (`test_fr_net_05_line_stop_rules_checked_before_sending`) | `npm test` | 0 | PASS |
| FR-NET-02: a revisited stop needs a confirmation before sending (`test_fr_net_02_revisited_stop_needs_confirmation`) | `npm test` | 0 | PASS |
| FR-NET-02: `LINE_CODE_TAKEN` keeps the input (`test_fr_net_02_line_code_taken_keeps_input`); an edit shows the code read-only and sends name and stops only, and a deactivated line is read-only (`test_fr_net_02_edit_line_keeps_code_read_only`); `LINE_IN_USE` keeps the line active (`test_fr_net_02_line_in_use_stays_active`) | `npm test` | 0 | PASS |
| FR-NET-03, FR-NET-04: staff create a draft for an active line, with today in Lisbon as the default first day, and the screen opens the draft (`test_fr_net_03_staff_create_draft_schedule`) | `npm test` | 0 | PASS |
| FR-NET-04, FR-NET-05: the form names each broken schedule rule and sends nothing; a 90-day window is accepted and a 91-day one is not (`test_fr_net_04_schedule_rules_checked_before_sending`) | `npm test` | 0 | PASS |
| NFR-DAT-03: a computed stop time of `24:03` reads `00:03 (next day)`, and trips are ordered by departure (`test_nfr_dat_03_schedule_stop_time_past_midnight`) | `npm test` | 0 | PASS |
| FR-NET-04: `SCHEDULE_CONFLICT` keeps the draft and offers no resend (`test_fr_net_04_publish_conflict_keeps_draft`); withdrawing a published schedule shows it withdrawn with no actions (`test_fr_net_04_withdraw_schedule`) | `npm test` | 0 | PASS |
| FR-OCC-01: staff change the capacity of a trip to come, and the trips reload (`test_fr_occ_01_staff_change_capacity_of_trip_to_come`); started and cancelled trips are read-only (`test_fr_occ_01_started_or_cancelled_trip_read_only`); `TRIP_STATE_INVALID` reloads the trips (`test_fr_occ_01_trip_started_meanwhile_reloads`) | `npm test` | 0 | PASS |
| NFR-DAT-03: on 2027-03-28, trips at 00:30Z and 09:00Z read 00:30 and 10:00 in Lisbon (`test_nfr_dat_03_trip_times_on_dst_day`) | `npm test` | 0 | PASS |
| NFR-COM-05, NFR-COM-06: an unconfirmed write says so with the correlation id, reloads the list, is sent once, and only a manual "Send again" repeats it (`test_nfr_com_05_unconfirmed_write_reports_and_reloads`); `CONCURRENT_CHANGE` offers the resend (`test_nfr_com_06_concurrent_change_offers_retry`); an unconfirmed create is not resent and keeps the input (`test_nfr_com_06_unconfirmed_create_not_resent`) | `npm test` | 0 | PASS |
| NFR-USA-04: the `en` and `pt` dictionaries have the same keys (`test_nfr_usa_04_language_switching`) | `npm test` | 0 | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 12 mutations, all killed: role gating ignored, `403` not obeyed, decreasing travel times allowed, the same stop twice in a row allowed, a revisit not confirmed, the 90-day window off by one, a started trip editable, a create resent like a change, no reload after an unconfirmed write, no reload after `TRIP_STATE_INVALID`, writes at 200 ms, unchanged stop fields sent | one replacement per mutation, then `npx vitest run src/staff` or `src/api/coreAdmin.test.ts` | 0 | PASS |
| The change and every spec are valid | `openspec validate add-web-network-administration --strict`, `openspec validate --all --strict` (11 passed) | 0 | PASS |
| The staff screens work against the deployed core | — | — | DEFERRED: checked here against contract-shaped fetch doubles only. Follow-up: the end-to-end staff journeys on the deployed system in #62. |
| Keyboard use and contrast of the new screens (NFR-USA-03) | — | — | DEFERRED: every field has a label, hints are linked with `aria-describedby`, and confirmations are labelled groups, but no automated accessibility audit ran. Follow-up: the WCAG 2.1 AA pass in #62. |

## AI-assisted rework

- Four of the new tests failed on their first run because of test queries, not the screens: a line appears in two selects; the service-status card has its own level-2 heading; both schedule sections were titled "Schedules". The list section is now "All schedules", which also reads better for staff.
- The "Last day" and "Priority" labels contained their hints, so a screen reader read the hint as part of the field name. The hints moved out of the labels and are linked with `aria-describedby`.
- jsdom checks native constraints when a submit button is clicked, so the rule tests submit the form directly to reach the screen's own checks, which name the rule.
- The trips screen first reloaded after every failed capacity change, which repeated the reload after an unconfirmed write. A `reloadWhenRejected` option now reloads after a `422` only, and the mutation run covers both reloads.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests.
