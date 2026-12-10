# Implementation Review

Evidence from 2026-12-10 on `feat/add-web-ticket-boarding`, from `main` at `410ebcb`. The rows were refreshed after Daniel's review of PR #165. The branch includes ticketing validation (#131) and the staff ticket reads (#155). The web commands ran in `web/` with Node.js 26.14.0 on Windows. CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 22 files, 225 tests passed, 13 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-VAL-01, FR-TKT-08: a passenger chooses Board on a day pass, line 7, a running trip and the preselected next stop, and validates. Ticketing receives the passenger's token, a new Idempotency-Key, and the ticket, trip and stop ids with `validated_at` `2026-12-07T10:00:00Z`. The screen says accepted, and the reloaded ticket shows 6 journeys (`test_fr_val_01_passenger_boards_running_trip`) | `npm test` | 0 | PASS |
| FR-VAL-01, TD-001: only scheduled trips inside their boarding window are offered, ordered by departure. A finished trip, a later trip and a cancelled trip are left out. With no running trip, the screen says so and Validate is disabled (`test_fr_val_01_passenger_boards_running_trip`, `test_fr_val_01_no_running_trip_message`) | `npm test` | 0 | PASS |
| FR-VAL-05: on a diverted trip, the not-served stop is replaced by its alternative, and the terminal is never offered (`test_fr_val_05_diversion_offers_the_alternative_stop`) | `npm test` | 0 | PASS |
| NFR-DAT-03: trips are read from yesterday's and today's Lisbon service days in one range. A trip of yesterday's service day is offered at 00:05 and not at its last stop's 00:20. At 00:30 Lisbon on both clock-change days (2027-03-28, 2026-10-25), at 00:30 the day after the spring change, and at 23:30 at the end of the 25-hour autumn day, the service days read are the Lisbon day before and the Lisbon day itself. A trip across the spring change runs at 01:05 UTC, with the second stop next, and not at 01:20 UTC (`test_nfr_dat_03_boarding_reads_yesterday_and_today`) | `npm test` | 0 | PASS |
| FR-VAL-03, NFR-USA-04: each of the six reason codes has its own sentence, each saying no journey was used. An unknown code is shown as the code, also `constructor`, which is not looked up on the object's prototype, and the ticket keeps its journeys; the texts exist in Portuguese (`test_fr_val_03_each_rejection_reason_translated`, `test_nfr_usa_04_boarding_in_portuguese`, type check of `pt.ts` against `en.ts`) | `npm test`, `npm run lint` | 0 | PASS |
| FR-VAL-01: `422 STOP_OUTSIDE_TRIP` and `404` are explained, say no journey was used, and Choose again sends a new key (`test_fr_val_01_stop_outside_trip_and_not_found_shown`) | `npm test` | 0 | PASS |
| FR-VAL-06, NFR-COM-06, TD-002: after a `503`, Try again sends the same key and body, and other Board buttons are disabled. A `503` with a code other than `DEPENDENCY_UNAVAILABLE` is also unconfirmed, and the attempt is offered again after a reload. A double press sends one request (`test_fr_val_06_unconfirmed_boarding_retried_with_same_key`, `test_fr_val_06_unconfirmed_boarding_survives_reload`, `test_fr_val_06_double_click_sends_once`) | `npm test` | 0 | PASS |
| NFR-COM-05, TD-002: the boarding times out at 2 s, not before, with one call to `/api/v1/validations` carrying the key and body (`test_nfr_com_05_boarding_times_out_after_2_s_without_retry`) | `npm test` | 0 | PASS |
| NFR-SEC-01, FR-TKT-06: Board appears only on a passenger's issued tickets with journeys left, never for visitors or staff. A `401` ends the session and keeps the attempt (`test_nfr_sec_01_board_only_on_usable_passenger_tickets`, `test_nfr_sec_01_boarding_401_expires_session_and_keeps_intent`) | `npm test` | 0 | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 20 mutations, all killed: cancelled trips offered, terminal instant inclusive, terminal offered for boarding, diversion alternative dropped, `503` treated as definitive, next stop not preselected, retry with a new key, `validated_at` recomputed on retry, intent not saved, `401` drops the intent, exhausted ticket can board, ticket not refreshed, reasons swapped, other boardings not blocked, yesterday not read, timeout 1 s, timeout 4 s, `Object.hasOwn` dropped, UTC date instead of the Lisbon date for the service days, the exhausted sentence without "No journey was used" | one text replacement per mutation, then `npx vitest run` on the affected test files | 0 | PASS |
| Spec delta and all specs are valid | `openspec validate add-web-ticket-boarding --strict`, `openspec validate --all --strict` (15 passed) | 0 | PASS |
| The client matches the merged contract: request body, Idempotency-Key, `200` with `decision` and `reason_code`, `422 STOP_OUTSIDE_TRIP`, `404`, `409` and `503`; the trip and stop rules mirror ticketing's boarding window and boarding stops | review of `contracts/openapi/ticketing-v1.yaml` and `openspec/specs/ticket-validation/spec.md` against `web/src/api/ticketing.ts` and `web/src/tickets/boarding.ts` | — | PASS |
| FR-VAL-01, FR-VAL-05, FR-OCC-02, NFR-PRF-02 on the real stack. Setup through the APIs: a new line of three stops 10 min apart, one trip departing 01:44 Lisbon, a 2-journey ticket type, a new passenger who bought one. Once the trip ran, two boardings through the web app in Chromium at Pixel 7 size. The only trip offered was the running one, and the stops offered were Terminal and Market, not the terminus Harbour. Each boarding showed "accepted" within 224 to 236 ms. The ticket showed 1, then 0 journeys left with the state "No journeys left", and its Board button went away. Ticketing reports `exhausted` with 0 journeys, and occupancy 2 of 50 at 01:44:07. | a Playwright script against `http://localhost:8080` (local Docker stack, web rebuilt from this branch) | 0 | PASS |
| Boarding is usable on phone-width screens and by keyboard | — | — | DEFERRED: the panel uses labelled selects and buttons and the existing styles, but no axe or viewport check was run on it. Follow-up: add a boarding journey to the Playwright suite of #62 (PR #160). |

## AI-assisted rework

- The first mutation run left two survivors:
  - **`503` treated as definitive.** The test's `503` had no body, which the client already maps to `DEPENDENCY_UNAVAILABLE`, so the explicit `503` check was never exercised. The reload test now answers `503 TRIP_BACKFILL_FAILED`, and the mutation is killed.
  - **Double-submit guard removed.** `startBoarding`'s busy check was unreachable, because Validate is disabled while busy. The check was removed, with a comment, and `test_fr_val_06_double_click_sends_once` covers the behaviour.
- The 2 s timeout had no test. `test_nfr_com_05_boarding_times_out_after_2_s_without_retry` was added, and it kills both the 1 s and 4 s mutations.
- The first spec delta's requirement was over 500 characters. Its detail moved into the scenarios.
- **Real-stack run:**
  - The screenshot showed the Validate and Cancel buttons touching the stop select. The button row moved inside the panel's form stack, which spaces it like the fields.
  - An occupancy read 0.3 s after the first accepted boarding still showed 0. Ticketing updated it 0.7 s after the boarding, which is its own asynchronous path, so no web change was made.
- **Preselected stop, observed on the real stack:** 5 s after the trip left its first stop, the preselected stop was already Market, the next one. A passenger boarding at the terminus right after departure has to change it. The reviewer decides between this and preselecting the stop most recently passed.
- **Daniel's review of PR #165:**
  - The spec delta now has a past-midnight and a clock-change scenario. `boardingServiceDays` moved to `boarding.ts` so the test can check the clock-change days.
  - The `TICKET_EXHAUSTED` text now says no journey was used, as TD-003 states.
  - The unused `REJECTION_REASONS` was removed, and reason codes are looked up with `Object.hasOwn`.
  - TD-002 now says why the web timeout sits above `config.yaml`'s 900 ms ticketing budget.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests. The human reviewer decides on:
  - the 2 s timeout;
  - preselecting the next stop;
  - showing Board on tickets outside their validity window, which ticketing then rejects in words.
