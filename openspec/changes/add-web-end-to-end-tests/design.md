# Design: Web End-to-End Tests and Accessibility

## Context

The pipeline already builds every image, starts the full Compose stack on a clean runner, waits for the health checks, probes `/health` and `/version`, and smoke-tests registration and sign-in with `curl`. Production deploys on the self-hosted runner of the VM, which probes the same endpoints and rolls back on failure (ADR-006). The VM is not reachable from GitHub-hosted runners.

The web app is React and TypeScript, tested with Vitest and Testing Library in jsdom (ADR-003). jsdom has no layout and no real focus order, so it cannot check contrast, rendered accessibility or keyboard paths.

ADR-015 records the tool choice. This document covers how the tests run, how they get their data, and how they wait.

## Goals / Non-Goals

**Goals**

- Drive the main passenger and staff journeys through the real web app and real backends (NFR-TST-03, NFR-TST-04).
- Check basic WCAG 2.1 AA on the loaded screens (NFR-USA-03).
- Run both automatically: the full journeys on every pipeline run, and a read-only check after each production deploy.

**Non-Goals**

- Cross-browser coverage. Chromium only.
- Visual regression testing.
- Load or performance testing (NFR-PRF-*).
- Journeys for every screen. Ticket validation, occupancy and the audit trail keep their component and integration tests.
- A keyboard journey for every screen. Issue #62 asks that all screens can be used with the keyboard; the tests drive sign-in and ticket purchase, and axe checks the names, roles and focusable controls of the rest (proposal, Out of Scope).
- A manual accessibility audit (screen readers, zoom). Automated rules catch part of WCAG only. This change covers what they detect, plus the keyboard sign-in and purchase paths.

## Decisions

### TD-001: Journeys run in the container job, on the stack it has just deployed

Implements: NFR-TST-03, NFR-TST-04

The `journeys` project runs inside `container-build-and-deploy-check`:

- after the health checks and the one-off steps pass;
- before "Probe backend health and version endpoints", which stops notification to check graceful degradation.

The steps are: set up Node 20, `npm ci`, install Chromium, create the staff account (TD-004), run `npx playwright test --project=journeys`. `E2E_BASE_URL` is `http://localhost:8080`, the web container's port. On failure, the HTML report and the traces are uploaded as an artifact for 7 days. The stack is torn down by the existing `always()` step.

One worker runs the tests in order. The journeys share one stack, the whole set takes about a minute, and one worker keeps the order of events in the logs readable.

No retries (`retries: 0`). A retry would hide a flaky step. The only asynchronous wait, the notification, is bounded explicitly (TD-006).

Alternatives:

- **A separate job.** Rejected. It would rebuild the images and start a second stack, for about five more minutes per run, and the container job already has a healthy stack.
- **Run after the probes, restarting notification.** Rejected. It adds a restart and its wait, for no gain.
- **Retries on CI.** Rejected, for the reason above.

### TD-002: Production gets a read-only smoke, run on the VM in the Playwright image

Implements: NFR-TST-03

After the deploy step succeeds, `deploy-production` runs a second step on the VM's runner:

- It runs `mcr.microsoft.com/playwright:v1.65.2-noble` with `--network host` and `E2E_BASE_URL=http://localhost:8080`.
- It runs `npx playwright test --project=smoke` on a copy of `web/` made inside the container, so the checkout on the VM keeps no `node_modules`.

The smoke project is read-only:

- it reads the health of core, ticketing and notification through the web proxy;
- it opens the home, lines, tickets and disruptions screens and expects their data or empty message, and no error notice.

It creates no account and writes no data, so production keeps no test records and no staff credential is needed there.

A smoke failure fails the run and does not roll back. The deploy step's probes already passed. A smoke failure points at the browser path (proxy, static files, a screen), which a person should look at. An automatic rollback on a check that ran after the version went live would hide the problem.

Alternatives:

- **Full journeys on production.** Rejected. They create accounts, tickets, lines and disruptions on the real system. That needs a staff credential on the VM and a cleanup policy, and it puts test data in front of passengers.
- **Run from a GitHub-hosted runner.** Not possible: the VM is reachable only from its own network.
- **Install Node and Chromium on the VM.** Rejected. The image pins the browser to the Playwright version and leaves the VM unchanged.
- **Roll back on a smoke failure.** Rejected, as above.

### TD-003: Each test sets up its own data through the staff APIs

Implements: NFR-TST-03, NFR-TST-04

`web/e2e/support/api.ts` signs in as staff and creates what the journeys need:

- three stops;
- a line through them;
- a schedule published from today for a week, every day, with six departures from 06:00 to 23:45;
- ticket types and disruptions where a test needs them.

Names carry a random run id (`E2E 3fa1c2 Terminal`). Two runs on the same stack, or a rerun locally, therefore never find each other's data. Data setup goes through the web proxy (`/api/core/...`), so the setup also exercises the paths the app uses. Passengers are new accounts with random passwords, never printed.

Nothing is cleaned up. The CI stack is torn down with its volumes, and a local stack is a developer's own.

The departures are spread over the day, and the disruption windows span two days. So every test finds trips in its window, whatever the time of the run, including runs near midnight in Lisbon.

Alternatives:

- **A SQL seed or a fixtures container.** Rejected. It bypasses the APIs and their validation, couples the tests to the table layout of three databases, and needs its own upkeep.
- **Create the data through the staff screens.** Rejected for setup. It is slow and would test the same screens in every journey. The staff screens are tested where they are the subject (TD-001 journeys) and by their component tests.

### TD-004: The staff account comes from the bootstrap command, with a run-only password

Implements: NFR-TST-03, FR-ACC-04

Core has no API to create a staff account; `python -m core.accounts.bootstrap_staff` is the only path (FR-ACC-04). Before the journeys, the pipeline:

- generates an email with a UUID and a 32-character hex password, masked with `::add-mask::`;
- writes both to `$GITHUB_ENV` as `E2E_STAFF_EMAIL` and `E2E_STAFF_PASSWORD` for the next step;
- runs `docker compose run --rm --no-deps -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD core python -m core.accounts.bootstrap_staff`, with the values passed by name so they never appear in the command line.

The account dies with the stack.

Locally, the same two variables name any staff account of the developer's stack.

Alternatives:

- **The `.env.example` staff values.** Rejected. The bootstrap command refuses the placeholder password, by design (NFR-SEC-02).
- **A GitHub secret.** Rejected. The stack is new on every run, so a fixed secret adds nothing and would need rotation.

### TD-005: axe-core checks the loaded screens against WCAG 2.0 and 2.1 A and AA

Implements: NFR-USA-03

`expectNoAxeViolations` runs `@axe-core/playwright` with the tags `wcag2a`, `wcag2aa`, `wcag21a` and `wcag21aa`. Any violation fails the test, and the message lists each rule and the elements it flagged.

Each screen is checked after a locator proves that its data has loaded, so axe sees the screen a person uses and not its loading state. The screens are:

- visitor: home, lines, a line, disruptions, tickets, account and the staff access notice;
- passenger: profile, subscriptions, notifications and tickets;
- staff: menu, disruptions, lines and ticket types.

Two tests use the keyboard alone, with a `tabTo` helper that presses Tab until a control has the focus, within a bounded number of steps:

- **Sign-in:** tab from the top of the account page to the email field (at most 30 steps), type, tab to the password, type and press Enter.
- **Ticket purchase:** a signed-in passenger tabs to Tickets in the primary navigation (at most 30 steps) and presses Enter, tabs to a new type's Buy button (at most 300 steps, because a reused local stack keeps earlier runs' types) and presses Enter, then presses Enter on Confirm payment.

The purchase test found a focus problem. Buy and Cancel replace the button that has the focus, so the browser moved the focus to the page body and the next Tab started from the top. `TicketsPage` now focuses Confirm payment when the confirmation opens, and that type's Buy button after Cancel. `test_nfr_usa_03_purchase_confirmation_keeps_keyboard_focus` checks both in the component tests.

The tests run on a phone viewport (Pixel 7), the shell's first target.

Violations found are fixed in the app, not excluded. A rule may be disabled only with a reason recorded here.

Alternatives:

- **Lighthouse.** Rejected. It also uses axe, but it scores pages instead of failing on each violation, and it adds a second browser driver.
- **`jest-axe` in the component tests.** Rejected as the only check. jsdom computes no styles, so axe skips contrast, the rule most likely to fail.
- **Every screen.** Rejected for now. The screens chosen hold the shared shell, every form pattern and every list pattern. The rest reuse them.
- **Keep Buy in place and open the confirmation beside it.** Rejected. The focus would stay on Buy, but a keyboard user would still have to find Confirm payment, and the screen would show Buy and Confirm for the same type at once. Moving the focus to the control that replaces the pressed one is the usual pattern for inline confirmations.
- **The `autoFocus` attribute on Confirm payment.** Rejected. It covers opening, not Cancel, so the two moves would use two mechanisms. Stable refs do both.

### TD-006: Asynchronous delivery is waited for by polling the screen, bounded

Implements: NFR-TST-03, FR-NOT-02

A notification goes through core's outbox, `core-worker`, RabbitMQ and notification before it shows. The subscription journey:

- registers the disruption after the passenger follows the line;
- opens Notifications;
- clicks Refresh until the notification shows, with `expect(...).toPass({ timeout: 60_000 })` and 2 seconds per attempt.

It never sleeps a fixed time.

The project rule "no sleeping or real clocks; inject time" applies to unit and integration tests. An end-to-end test of the deployed system runs on the system's own clock by definition. TD-003 makes the tests independent of the time of day instead.

Alternatives:

- **Read the notification API in a loop.** Rejected. The journey is about what the passenger sees.
- **A fixed wait.** Rejected: slow when delivery is fast, flaky when it is slow.

### TD-007: Vitest and the type check keep the two test levels apart

Implements: NFR-TST-05

- Vitest's `include` is `src/**/*.test.{ts,tsx}`, so it never loads the Playwright specs.
- `web/e2e/tsconfig.json` extends the app's config and adds Node types.
- `frontend-build` runs `npx tsc --noEmit -p e2e`, so a type error in the e2e code fails the fast job, not the container job.
- `npm run lint` checks both.
- The web image copies only `src`, `index.html` and the configs, so `e2e/` and the new dev dependencies never reach production.

## Risks / Trade-offs

- **[Flaky journeys]** → Each locator waits on visible state, never on time. Data is unique per run (TD-003). Only the notification wait is asynchronous (TD-006). A failure keeps the trace.
- **[Longer pipeline]** → About two minutes in the container job: Chromium install and about a minute of tests. Accepted for NFR-TST-03.
- **[Production smoke depends on the npm registry]** → The smoke step runs `npm ci` from the public registry on every deploy. A registry outage fails the run although production is healthy. Accepted: the failure happens after the deploy's own probes, does not roll back, and its log names `npm ci`. A rerun once the registry is back is enough.
- **[Production smoke needs the Playwright image]** → About 2 GB, pulled once. `prune_old_images` removes only `metroisjustabus/*` images, so the Playwright image stays cached between deploys.
- **[Automated accessibility is partial]** → axe catches about a third to a half of WCAG issues. The keyboard tests add the two main keyboard paths. A manual audit stays outside this change.
- **[Staff screens change]** → The journeys select by role and visible text, the same way the component tests do, so a renamed label breaks both levels together.

## Migration Plan

- No data or service migration.
- **Rollback.** Revert the commit. The new CI steps and the dev dependencies go with it.
- **Production step fails on the VM** (for example, image pull blocked): remove the step, and the rest of the deploy is unchanged.
