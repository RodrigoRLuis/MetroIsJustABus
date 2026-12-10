# Tasks: Web End-to-End Tests and Accessibility

## 1. Tooling

- [x] 1.1 Add `@playwright/test` 1.65.2, `@axe-core/playwright` 4.14.1 and `@types/node` 20.19.43 as exact web dev dependencies. Record the choice in ADR-015. (Refs: NFR-TST-03, NFR-USA-03, TD-005)
- [x] 1.2 Add `web/playwright.config.ts` with the `journeys` and `smoke` projects, one worker, no retries and a Pixel 7 viewport. Base URL from `E2E_BASE_URL`, default `http://localhost:8080`. Add `web/e2e/tsconfig.json`, and the `e2e` and `e2e:smoke` scripts. Make `lint` type-check the e2e code. Limit Vitest to `src/`. Verify with `npm run lint`, `npm test` and `npx playwright test --list`. (Refs: NFR-TST-03, NFR-TST-05, TD-001, TD-007)

## 2. Journeys

- [x] 2.1 Write `web/e2e/support/api.ts`: staff sign-in from `E2E_STAFF_EMAIL` and `E2E_STAFF_PASSWORD`, new passengers, and a seeded network with stops, a line and a published schedule. Every name carries a run id. Write `web/e2e/support/ui.ts` with the sign-in, navigation and axe helpers. (Refs: NFR-TST-03, NFR-TST-04, TD-003, TD-005)
- [x] 2.2 Passenger journeys in `web/e2e/journeys/passenger.spec.ts`: `test_nfr_tst_03_fr_inf_01_visitor_consults_line_stops_and_disruption`, `test_nfr_tst_03_fr_tkt_03_passenger_registers_and_buys_a_ticket` and `test_nfr_tst_03_fr_sub_01_follower_is_notified_of_a_disruption`. Verify with `npm run e2e` against a local stack. (Refs: NFR-TST-03, FR-INF-01, FR-INF-02, FR-TKT-03, FR-SUB-01, FR-NOT-02, TD-003, TD-006)
- [x] 2.3 Staff journeys in `web/e2e/journeys/staff.spec.ts`: `test_nfr_tst_03_fr_dis_01_staff_previews_registers_and_resolves_a_disruption` and `test_nfr_tst_03_fr_acc_04_passenger_area_hides_staff_operations`. Verify with `npm run e2e`. (Refs: NFR-TST-03, FR-DIS-01, FR-DIS-02, FR-ACC-04, TD-004)

## 3. Accessibility

- [x] 3.1 Axe and keyboard checks in `web/e2e/journeys/accessibility.spec.ts`: `test_nfr_usa_03_visitor_screens_pass_axe`, `test_nfr_usa_03_passenger_screens_pass_axe`, `test_nfr_usa_03_staff_screens_pass_axe` and `test_nfr_usa_03_sign_in_with_the_keyboard_alone`. Fix every violation they report in the app (none were found). Verify with `npm run e2e` and `npm test`. (Refs: NFR-USA-03, TD-005)
- [x] 3.2 Keyboard purchase in `web/e2e/journeys/accessibility.spec.ts` (`test_nfr_usa_03_buy_a_ticket_with_the_keyboard_alone`). Fix what it finds in the app: `web/src/tickets/TicketsPage.tsx` moves the focus to Confirm payment when the confirmation opens and back to Buy on Cancel (`test_nfr_usa_03_purchase_confirmation_keeps_keyboard_focus` in `web/src/tickets/tickets.test.tsx`). Name the component tests of the "A backend is unavailable" scenario, and check the alert role in `test_fr_dis_02_disruption_list_down_offers_retry`. Verify with `npm run e2e`, `npm test` and a mutation run. (Refs: NFR-USA-03, TD-005)

## 4. Pipeline

- [x] 4.1 Write `web/e2e/smoke/production.spec.ts` (`test_nfr_tst_03_smoke_every_backend_answers_through_the_web_proxy`, `test_nfr_tst_03_smoke_public_screens_load_their_data`). Verify with `npm run e2e:smoke` against a local stack. (Refs: NFR-TST-03, TD-002)
- [x] 4.2 In `.github/workflows/ci-cd.yml`:
  - `frontend-build` type-checks the e2e code;
  - the container job creates the run's staff account, runs the journeys before the notification-stop probe and uploads the report on failure;
  - `deploy-production` runs the smoke project in the Playwright image after a healthy deploy.

  Verify that the YAML parses. The pipeline run of the PR is the evidence. (Refs: NFR-TST-03, NFR-TST-04, NFR-TST-05, TD-001, TD-002, TD-004, TD-007)

## 5. Verification and review evidence

- [x] 5.1 Run `npm run lint`, `npm test`, `npm run build` and `npm run e2e` in `web/`, then `openspec validate add-web-end-to-end-tests --strict` and `openspec validate --all --strict`. (Refs: NFR-TST-03, NFR-TST-05, NFR-USA-03)
- [x] 5.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #62 on `test/add-web-end-to-end-tests` with green CI and a teammate's approval.
- The production smoke runs for the first time on the push to `main` after merge. Check that run.
- Archive `add-web-end-to-end-tests` as the last commit of the implementation PR, once a human asks.
