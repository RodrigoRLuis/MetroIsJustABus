# Implementation Review

Evidence from 2026-12-09 on `feat/add-web-notification-time-windows`, branched from `main` at `a1242fe`. The web commands ran in `web/` with Node.js 26.14.0 on Windows; CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 21 files, 212 tests passed. 17 of them are new in this change:
- 15 in `web/src/notifications/timeWindows.test.tsx`;
- 2 in `web/src/api/notification.test.ts`.

`test_nfr_sec_01_subscriptions_screen_visitor_and_staff` in `web/src/notifications/subscriptions.test.tsx` was extended to the windows section.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-SUB-04, NFR-COM-03: `NotificationClient` reads and replaces the windows at the contract's path, with the passenger token and the `{"time_windows": [...]}` body (`test_fr_sub_04_client_reads_and_replaces_time_windows`) | `npm test` | 0 | PASS |
| NFR-COM-05: the save times out after 1 s and is not retried by the client (`test_nfr_com_05_windows_save_times_out_after_1_s_without_retry`) | `npm test` | 0 | PASS |
| FR-SUB-04: a passenger without windows is told notifications arrive at any time, and the read carries the passenger token (`test_fr_sub_04_no_windows_means_any_time`) | `npm test` | 0 | PASS |
| FR-SUB-04: a window added with `Fri` then `Mon` ticked is sent with the days as `["mon", "fri"]`; the unsaved note clears after the save, and the window is shown again when the screen is reopened (`test_fr_sub_04_window_added_and_saved`) | `npm test` | 0 | PASS |
| FR-SUB-04: windows that arrive with Flask's sorted keys (`end` before `start`) show no unsaved note until the passenger changes something, and undoing the change clears it again (`test_fr_sub_04_unsaved_note_only_after_a_change`) | `npm test` | 0 | PASS |
| FR-SUB-04: changing one window and removing another sends the changed list; removing the last sends an empty list and shows "any time" (`test_fr_sub_04_windows_changed_and_removed`) | `npm test` | 0 | PASS |
| FR-SUB-04, NFR-DAT-03: `22:00` to `02:00` reads "until 02:00 the next day", `00:00` to `00:00` reads "All day", and saving sends the times as stored (`test_fr_sub_04_window_past_midnight_and_whole_day`) | `npm test` | 0 | PASS |
| NFR-DAT-03: a Sunday window from `07:00` to `09:30` is sent as typed, with no UTC conversion (`test_nfr_dat_03_window_times_sent_as_wall_clock`) | `npm test` | 0 | PASS |
| NFR-SEC-08: a window without days, or with an empty time, is named by number and nothing is sent (`test_fr_sub_04_window_rules_checked_before_sending`); at 10 windows "Add a window" is disabled and the limit is stated (`test_fr_sub_04_at_most_ten_windows`) | `npm test` | 0 | PASS |
| NFR-SEC-08: a `400 VALIDATION_ERROR` shows Notification's message after a translated sentence, offers no retry, and keeps every field typed (`test_nfr_sec_08_refused_windows_keep_input`) | `npm test` | 0 | PASS |
| NFR-SEC-08: editing after a refused or failed save clears the old alert, and a later rule shows on its own (`test_fr_sub_04_edit_clears_previous_save_error`) | `npm test` | 0 | PASS |
| NFR-AVL-03, NFR-COM-05: a `503` on the windows read shows the `correlation_id` and a retry in the windows section, while the subscriptions and the event types load and work (`test_nfr_avl_03_windows_unavailable_keeps_subscriptions`) | `npm test` | 0 | PASS |
| NFR-COM-06: a failed save retried sends the same body, and the list is stored once (`test_nfr_com_06_failed_windows_save_repeats_same_body`) | `npm test` | 0 | PASS |
| FR-SUB-04: while a save is in flight the windows, remove, add and save controls are disabled; afterwards they are enabled again, on the same elements (`test_fr_sub_04_windows_disabled_while_saving`) | `npm test` | 0 | PASS |
| NFR-SEC-01: a `401` on the read keeps the session and offers a retry; a `401` on the save ends it (`test_nfr_sec_01_windows_read_401_keeps_session_save_401_expires`); visitors and staff see no windows section and send no Notification request (`test_nfr_sec_01_subscriptions_screen_visitor_and_staff`) | `npm test` | 0 | PASS |
| NFR-USA-04: every new text exists in `en` and `pt`: the key sets are compared by `test_nfr_usa_04_language_switching` in `web/src/i18n/i18n.test.tsx`, and `pt` is typed as `TranslationDictionary` | `npm test` | 0 | PASS |
| NFR-USA-04: the window sentences are whole translated sentences with placeholders, so Portuguese keeps its own word order ("Das 22:00 às 02:00 do dia seguinte", "Janela 2", "Remover janela 1") (`test_nfr_usa_04_window_sentences_in_portuguese`) | `npm test` | 0 | PASS |
| NFR-TST-05: type check | `npm run lint` | 0 | PASS |
| NFR-TST-05: production build | `npm run build` | 0 | PASS |
| The change is valid | `openspec validate add-web-notification-time-windows --strict` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 14 mutations, all killed: days sent in the order ticked, rules not checked, more than 10 windows offered, a `400` offered a retry like a `503`, a `401` on save not ending the session, past midnight not explained, a whole day not recognised, windows editable while saving, the answer not shown after a save, every window re-created on save, the save using the read timeout, the draft compared with the stored list as JSON text, an edit keeping an old save error, the past-midnight sentence taken from the same-day key | one replacement per mutation, then `npx vitest run src/notifications src/api/notification.test.ts` | 0 | PASS |
| NFR-TST-06: the tests do not depend on fast reads: with the windows, preferences and subscriptions reads slowed by 300 ms in the fetch double, the 50 notification tests pass | `npx vitest run src/notifications` | 0 | PASS |
| The section works against the deployed Notification | — | — | DEFERRED: checked here against a contract-shaped fetch double only. Follow-up: the end-to-end passenger journeys on the deployed system in #62. |
| Keyboard use and contrast of the section (NFR-USA-03) | — | — | DEFERRED: every field has a label, each window and its days are labelled groups, and focus stays on a window across a save, but no automated accessibility audit ran. Follow-up: the WCAG 2.1 AA pass in #62. |

## AI-assisted rework

- The first draft of the spec had one requirement over 500 characters, which `--strict` refuses. It is now two: editing and saving, and the rules checked before sending.
- The first run of `test_fr_sub_04_windows_disabled_while_saving` failed after the save: the section gave every window a new React key when it loaded Notification's answer, so React rebuilt the list, and a keyboard user would lose focus on every save. A window now keeps its key by position, since Notification answers in the order sent. The mutation run checks this.
- The manual check on a local stack (core, notification and web from this branch) found "You have unsaved changes" shown for stored windows nobody had changed. The section compared the draft with Notification's answer as JSON text, and Flask sorts JSON keys, so `{days, end, start}` never matched `{days, start, end}`; the fetch double kept insertion order, so no test saw it. Windows are now compared by value, and `test_fr_sub_04_unsaved_note_only_after_a_change` sends keys in Flask's order. Putting the text comparison back makes that test fail.
- During that run, one full-suite run failed `test_fr_dis_01_staff_register_line_cancellation_after_preview`, a staff test from #143 that this change does not touch, while the local Docker stack was running. It passed three times on its own and in two more full runs, also with every staff read slowed by 300 ms, so it is most likely the 1 s wait of Testing Library under CPU load rather than an ordering race. Not changed here; worth watching in CI.
- The PR review (#150) found:
  - NFR-COM-03, NFR-USA-01 and NFR-USA-03 listed in the proposal but on no `Implements:` line, which breaks the traceability chain. The first requirement now carries them. NFR-TST-05, cited here, is now in the proposal's `Requirements:` line.
  - An alert from a refused or failed save stayed on screen after the passenger fixed the input. Every edit now clears it, tested by `test_fr_sub_04_edit_clears_previous_save_error`. Clearing it also when a rule stops a save was tried and dropped: a rule can only fail after an edit, which already clears it, and the mutation run showed that line could not change any outcome.
  - Sentences joined from fragments ("From" + time + "until" …). They are now whole keys with placeholders, filled by a small `fill` helper in `web/src/i18n/index.tsx`, so each language keeps its word order.
- `config.yaml` asks clients to branch on the error `code`, never the `message`. The section decides by `VALIDATION_ERROR` and only shows the `message`, as #134 asks.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests.
