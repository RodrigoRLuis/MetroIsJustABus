import { defineConfig, devices } from "@playwright/test";

// End-to-end tests against a running stack (NFR-TST-03, ADR-015). Nothing is started here: E2E_BASE_URL names
// the web container of a stack that is already up, by default the local Compose one.
//   journeys: full passenger and staff journeys and the accessibility checks; they write data, so they run only
//             on the throwaway CI stack (or a local one). They need E2E_STAFF_EMAIL and E2E_STAFF_PASSWORD.
//   smoke:    read-only checks, safe on production, run on the VM after each deploy.
export default defineConfig({
  testDir: "./e2e",
  // One worker: the journeys share one stack, and a run takes about a minute.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  // Asynchronous delivery is waited for explicitly; a retry would only hide a flaky step.
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    // Phone screen first (the shell's mobile-first layout); English is the default locale.
    ...devices["Pixel 7"],
    locale: "en-GB",
    timezoneId: "Europe/Lisbon",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "journeys", testMatch: "journeys/**/*.spec.ts" },
    { name: "smoke", testMatch: "smoke/**/*.spec.ts" },
  ],
});
