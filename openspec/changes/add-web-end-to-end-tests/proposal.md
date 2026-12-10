# Proposal

## Why

Issue #62 asks for two things that no test covers yet:

- **End-to-end journeys on the deployed system.** Every component has unit, integration and contract tests, and the pipeline starts the whole stack. But only one smoke check (register, sign in, read `/accounts/me`) drives it, and only through the API. No test opens the web app against real backends. So a broken proxy path, a contract drift between web and a backend, or a lost event between core and notification would reach `main` unnoticed.
- **Basic WCAG 2.1 AA.** The project rules ask for keyboard navigation, labelled fields and enough contrast (`openspec/config.yaml`, Web). Component tests check labels one screen at a time, but nothing checks the rendered pages as a whole.

Earlier changes deferred their deployed-system claims to this issue, for example the reinstated-trip text of `show-reinstated-trip-text`.

Requirements: NFR-TST-03 (Must), NFR-USA-03 (Could), NFR-TST-04 (Must), NFR-TST-05 (Must), FR-INF-01 (Must), FR-INF-02 (Must), FR-TKT-03 (Must), FR-SUB-01 (Must), FR-NOT-02 (Must), FR-DIS-01 (Must), FR-DIS-02 (Must), FR-ACC-04 (Must)

## What Changes

- Add Playwright end-to-end tests in `web/e2e/` with two projects (ADR-015):
  - **`journeys`** drives the app as a visitor, a passenger and a staff member:
    - consultation of a line, its stops and a disruption;
    - registration and ticket purchase;
    - following a line and receiving the notification of a disruption;
    - staff disruption preview, registration and resolution;
    - the staff area refused to a visitor;
    - axe checks of the main screens, and sign-in and ticket purchase with the keyboard alone.

    The journeys write data, so they run only on a throwaway stack.
  - **`smoke`** is read-only: it opens public screens and reads the proxied health endpoints.
- The journeys set up their own data through the staff APIs, with names unique to the run. The staff account comes from the existing bootstrap command, with a password generated for the run.
- CI runs the journeys in `container-build-and-deploy-check`, on the stack it has just deployed, before the probes stop notification. On failure it uploads the Playwright report.
- The production deploy runs the smoke project on the VM after a healthy deploy, in the Playwright image. A failure fails the run without rolling back.
- `frontend-build` type-checks the end-to-end code. Vitest runs `src/` only.
- Any axe violation or keyboard problem the checks find is fixed in the app. The keyboard purchase found one: Buy and Cancel replace the focused button, so the focus fell back to the top of the page. It now moves to Confirm payment, and back to Buy on Cancel.

## Out of Scope

- **Keyboard use of every screen.** Issue #62 asks that all screens can be used with the keyboard. The tests drive the two main paths with the keyboard alone: sign-in and ticket purchase. On the other screens, axe checks what keyboard use depends on (names, roles, labels, focusable controls), but no test tabs through them. A keyboard journey for the staff disruption form is a follow-up.
- A manual audit with screen readers and zoom.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `delivery-pipeline`: adds the end-to-end journeys on the development deployment and the read-only smoke after the production deploy (NFR-TST-03, NFR-TST-04).
- `web-app-shell`: adds basic WCAG 2.1 AA, checked on the deployed screens (NFR-USA-03).

## Impact

- **Owning component**: `web` owns the tests and the accessibility requirement (`web/e2e/`, `web/playwright.config.ts`). The pipeline belongs to the whole team (`.github/workflows/ci-cd.yml`).
- **Other components**: none changed. The journeys call core, ticketing and notification only through their published APIs and the web proxy. They use `core.accounts.bootstrap_staff` as it is.
- **Contracts**: consumes `contracts/openapi/core-v1.yaml`, `ticketing-v1.yaml` and `notification-v1.yaml` for data setup. No contract change.
- **Events and migrations**: none.
- **Tests**: new end-to-end level (Playwright). Unit and component tests are unchanged.
- **Dependencies**: `@playwright/test` 1.65.2, `@axe-core/playwright` 4.14.1 and `@types/node` 20, all web dev dependencies. None reaches the production image.
- **Deployment / configuration**: the container job gains about two minutes. The production job needs Docker on the VM, which it already has, and pulls `mcr.microsoft.com/playwright:v1.65.2-noble` once.
- **Documentation**: ADR-015.
