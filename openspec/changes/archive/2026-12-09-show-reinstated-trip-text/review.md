# Implementation Review

Evidence from 2026-12-09 on `fix/show-reinstated-trip-text`, branched from `main` at `6b15f2b`, after #129. The web commands ran in `web/` with Node.js 26.14.0 on Windows; CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 16 files, 129 tests passed, 1 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-NOT-02, FR-NOT-06: a `core.trip.reinstated` notification with `event_type` `cancellation` says the trip is back in the schedule but stays cancelled. One with `schedule_change` says the trip runs again. Both keep the trip's details (`test_fr_not_06_reinstated_trip_text_by_event_type`) | `npm test` | 0 | PASS |
| NFR-USA-04: both texts exist in English and Portuguese and are shown after switching language (`test_fr_not_06_reinstated_trip_text_by_event_type`); `en` and `pt` have the same keys (`test_nfr_usa_04_language_switching`) | `npm test` | 0 | PASS |
| NFR-MNT-02: the other change types keep their sentences; the existing history tests pass unchanged | `npm test` | 0 | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new test detects broken logic. 2 mutations, both killed: the old single sentence for every reinstated trip, and the mapping swapped | one replacement per mutation, then `npx vitest run src/notifications/history.test.tsx` | 0 | PASS |
| The change and every spec are valid | `openspec validate show-reinstated-trip-text --strict`, `openspec validate --all --strict` (12 passed) | 0 | PASS |
| The sentence for a reinstated trip delivered by the deployed notification service | — | — | DEFERRED: core writes `core.trip.reinstated` only when a schedule brings a withdrawn trip back, and the end-to-end journeys run in #62. Follow-up: a subscriptions journey in #62. |

## AI-assisted rework

- The issue gave example texts. The English ones are used as given. The Portuguese ones are new, and the runs-again text in both languages drops "cancelled", since the trip came back from a withdrawal.
- `notify.change.trip.updated` stays: notifications delivered before #129 may still carry `core.trip.updated`, and the contract keeps the value.
- Claude Code (Opus 5.5) drafted the artifacts, code and test.
