# Implementation Review

Evidence from 2026-12-10 on `test/add-web-end-to-end-tests`, branched from `main` at `39008ed` and fast-forwarded to `c5415a6` (#151) before committing; lint, the 195 unit tests and the e2e test listing were rerun there.

- **Web commands:** run in `web/` with Node.js 26.14.0 on Windows. CI uses Node.js 20.
- **Stack under test:** the local Compose stack at `http://localhost:8080`, built from `feat/add-web-notification-time-windows` (#150). That branch is `main` plus the time windows section, so every screen and API the journeys use is the same as on `main`.
- **Staff account:** created with `python -m core.accounts.bootstrap_staff` and passed in `E2E_STAFF_EMAIL` and `E2E_STAFF_PASSWORD`.

`npm run e2e` below is `npx playwright test --project=journeys`.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| NFR-TST-03, FR-INF-01, FR-INF-02: a visitor finds the seeded line marked as disrupted, opens it, sees its three stops in order, and finds the disruption on the Disruptions screen (`test_nfr_tst_03_fr_inf_01_visitor_consults_line_stops_and_disruption`) | `npm run e2e` | 0 | PASS |
| NFR-TST-03, FR-ACC-01, FR-TKT-03: a new passenger registers through the form, signs in, buys a ticket with the simulated payment, and sees it under My tickets (`test_nfr_tst_03_fr_tkt_03_passenger_registers_and_buys_a_ticket`) | `npm run e2e` | 0 | PASS |
| NFR-TST-03, NFR-TST-04, FR-SUB-01, FR-NOT-02: a passenger follows a line. A disruption registered on it afterwards travels through core's outbox, `core-worker`, RabbitMQ and notification, and shows in the passenger's notifications (`test_nfr_tst_03_fr_sub_01_follower_is_notified_of_a_disruption`) | `npm run e2e` | 0 | PASS |
| TD-006: the notification wait is bounded and fails when delivery stops. With `core-worker` stopped, the same test fails after 60 s on the missing notification | `docker compose stop core-worker`, then `npx playwright test --project=journeys -g follower_is_notified`, then `docker compose start core-worker` | 1 (expected) | PASS |
| NFR-TST-03, FR-DIS-01, FR-DIS-02: a staff member previews a whole-line cancellation (1 line, its stops, at least 1 trip), registers it, finds it in the list and resolves it, and the disruption turns read-only (`test_nfr_tst_03_fr_dis_01_staff_previews_registers_and_resolves_a_disruption`) | `npm run e2e` | 0 | PASS |
| FR-ACC-04: a visitor who opens `/staff/disruptions` gets the staff access notice and no staff form (`test_nfr_tst_03_fr_acc_04_passenger_area_hides_staff_operations`) | `npm run e2e` | 0 | PASS |
| NFR-USA-03: axe finds no WCAG 2.0 or 2.1 A or AA violation on the visitor, passenger and staff screens of TD-005, once each screen has loaded (`test_nfr_usa_03_visitor_screens_pass_axe`, `test_nfr_usa_03_passenger_screens_pass_axe`, `test_nfr_usa_03_staff_screens_pass_axe`). No violation was found, so no fix to the app was needed | `npm run e2e` | 0 | PASS |
| TD-005: the axe helper fails on real violations. A temporary probe added an unlabelled input and `#eeeeee` text to the account screen, and the helper failed naming `label` and `color-contrast`. The probe was deleted afterwards | temporary `e2e/journeys/zz-probe.spec.ts`, `npx playwright test e2e/journeys/zz-probe.spec.ts` | 1 (expected) | PASS |
| NFR-USA-03: sign-in works with the keyboard alone: Tab to the email, type, Tab to the password, type, Enter (`test_nfr_usa_03_sign_in_with_the_keyboard_alone`) | `npm run e2e` | 0 | PASS |
| TD-003: the data is unique per run. A second run on the same stack, right after the first, passes again (9 passed in 18.2 s) | `npm run e2e`, twice | 0 | PASS |
| TD-002: the read-only smoke passes against a running stack (`test_nfr_tst_03_smoke_every_backend_answers_through_the_web_proxy`, `test_nfr_tst_03_smoke_public_screens_load_their_data`) | `npx playwright test --project=smoke` | 0 | PASS |
| TD-007, NFR-TST-05: the app and the e2e code type-check, Vitest runs only `src/` (195 tests passed), and the production build passes | `npm run lint`, `npm test`, `npm run build` | 0 | PASS |
| The change and every spec are valid | `openspec validate add-web-end-to-end-tests --strict`, `openspec validate --all --strict` (14 passed) | 0 | PASS |
| TD-001, TD-004: the container job creates the run's staff account, runs the journeys on the CI stack and uploads the report on failure | [run 48451457797](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48451457797): `bootstrap_staff` ran, 8 of 9 journeys passed, and the one failure uploaded `playwright-report` (artifact 16358687010). That failure was the test locator fixed below | 1 | PASS for the wiring. A green run of this PR is still due |
| TD-002: the smoke runs on the production VM after a healthy deploy, in `mcr.microsoft.com/playwright:v1.65.2-noble` | — | — | DEFERRED: `deploy-production` runs only on a push to `main`. Follow-up: check the first `main` run after merge. |
| The reinstated-trip text delivered by the deployed system, deferred to #62 by `show-reinstated-trip-text` | — | — | DEFERRED: the journey needs a schedule that withdraws a trip and another that brings it back, a setup as large as this whole change. Follow-up: a new issue for a schedule-change journey, built on `seedNetwork`. |

## AI-assisted rework

- The UI labels and API shapes came from the component tests and `contracts/`. The first local run passed without changes, so the probes above check that the tests can fail: for axe, and for the notification wait.
- The disruption windows start now and span two days, and the schedule's departures run from 06:00 to 23:45. This keeps the journeys independent of the time of day (TD-003). A first draft started the staff disruption a minute ahead, which would have made it planned rather than in effect, so it could not be resolved.
- The headings in the axe tests match exactly. A substring match on "Lines" would also have matched "All lines".
- **First CI run of PR #160:** `test_nfr_usa_03_visitor_screens_pass_axe` failed with a strict-mode error.
  - Its readiness check looked up the line page's "Schedule" region. Once the timetable loads, that name matches both the section and the scrollable table.
  - Locally the check had run before the data arrived, so it matched only the section.
  - The check now waits for the timetable's "Trip 1" column header, which is also what the axe scan needs loaded.
  - After the fix, the accessibility spec passed 3 times in a row and all 9 journeys passed on the local stack (`npx playwright test --project=journeys --repeat-each=3 accessibility`, then `npx playwright test --project=journeys`, exit 0).
