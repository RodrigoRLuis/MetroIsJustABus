# ADR-015: Web End-to-End and Accessibility Testing

- Status: Proposed
- Date: 2026-12-09
- Change: `add-web-end-to-end-tests` (TD-001, TD-002, TD-005)
- Builds on: ADR-002 (pipeline), ADR-003 (web testing with Vitest), ADR-006 (production deployment)

## Context

NFR-TST-03 requires automated end-to-end tests on the deployed system. NFR-USA-03 asks for basic WCAG 2.1 AA in the web app.

The web app's tests run in jsdom (ADR-003). jsdom has no layout, no computed styles and no real focus order, so it cannot check contrast or a keyboard path, nor drive the app against real backends.

The pipeline already deploys the whole stack on a clean runner. Production runs on a VM that only its self-hosted runner can reach.

## Decision

1. **Playwright drives the end-to-end tests** (`@playwright/test`, pinned at 1.65.2), in TypeScript, in `web/e2e/`, with Chromium only. It is a web dev dependency and never reaches the production image.
2. **axe-core checks accessibility** through `@axe-core/playwright` (pinned at 4.14.1). It checks the WCAG 2.0 and 2.1 A and AA rules on the loaded screens and fails on any violation.
3. **Two projects with different rights:**
   - `journeys` writes data and runs only on a throwaway stack: the development deployment in CI, or a developer's own stack.
   - `smoke` is read-only and runs against production after each healthy deploy.
4. **On the VM, the tests run in the official Playwright image** (`mcr.microsoft.com/playwright:v1.65.2-noble`, same version as the package). The VM needs no Node or browser installed.
5. **Versions move together.** A Playwright upgrade changes the package, the lock file and the image tag in `.github/workflows/ci-cd.yml` in one commit.

## Consequences

- One more test level, in the same language as the app, using the same role-and-label queries as the component tests.
- The container job runs about two minutes longer. The production job pulls a 2 GB image once.
- Contrast and keyboard paths are checked on real rendering. Automated rules cover only part of WCAG, so the claim stays "basic" AA.
- Production keeps no test data: the read-only project is the only one that touches it.

## Alternatives

- **Cypress.** Rejected. Its runner works inside the browser, so multi-tab and API setup are less direct. Its parallel runs and dashboard are paid features we would not use, and Playwright's traces are enough for debugging.
- **Selenium WebDriver.** Rejected. It needs a separate driver per browser, its waiting is manual, and it gives no trace viewer.
- **Python and pytest-playwright.** Rejected. The journeys use the web app's labels and routes, which live in TypeScript. Keeping the tests next to the app lets one change update both.
- **Lighthouse or pa11y for accessibility.** Rejected. Both score pages or wrap axe, and add a second browser driver. axe inside Playwright checks the same rules in the same session as the journeys.
