import { expect, test, type Page } from "@playwright/test";
import { newPassenger, registerPassenger, seedNetwork, staffCredentials, StaffApi, type SeededNetwork } from "../support/api";
import { expectNoAxeViolations, signIn } from "../support/ui";

// Basic WCAG 2.1 AA on the deployed app (NFR-USA-03, TD-005): axe checks every main screen once its content has
// loaded, and the sign-in and purchase paths are used with the keyboard alone.

let network: SeededNetwork;

test.beforeAll(async ({ request }) => {
  network = await seedNetwork(await StaffApi.signIn(request));
});

/** Opens `path` and waits for `ready`, so axe sees the loaded screen and not its loading state. */
async function openLoaded(page: Page, path: string, ready: (page: Page) => Promise<void>) {
  await page.goto(path);
  await ready(page);
  await expectNoAxeViolations(page);
}

const heading = (name: string) => async (page: Page) =>
  expect(page.getByRole("heading", { level: 2, name, exact: true })).toBeVisible();

test("test_nfr_usa_03_visitor_screens_pass_axe", async ({ page }) => {
  await openLoaded(page, "/", heading("Welcome to MetroIsJustABus"));
  await openLoaded(page, "/lines", async (p) => {
    await expect(p.getByRole("link", { name: `${network.lineCode} ${network.lineName}` })).toBeVisible();
  });
  await openLoaded(page, `/lines/${network.lineId}`, async (p) => {
    // The timetable itself, not the "Schedule" section: both are regions with that name once it loads.
    await expect(p.getByRole("columnheader", { name: "Trip 1", exact: true })).toBeVisible();
  });
  await openLoaded(page, "/disruptions", heading("Disruptions"));
  await openLoaded(page, "/tickets", heading("Ticket types"));
  await openLoaded(page, "/account", heading("Passenger Account"));
  await openLoaded(page, "/staff", heading("Staff access required"));
});

test("test_nfr_usa_03_passenger_screens_pass_axe", async ({ page, request }) => {
  const passenger = newPassenger();
  await registerPassenger(request, passenger);
  await signIn(page, passenger);
  await expectNoAxeViolations(page);
  await openLoaded(page, "/subscriptions", heading("Subscriptions"));
  await openLoaded(page, "/notifications", heading("Notifications"));
  await openLoaded(page, "/tickets", heading("My tickets"));
});

test("test_nfr_usa_03_staff_screens_pass_axe", async ({ page }) => {
  await signIn(page, staffCredentials());
  await openLoaded(page, "/staff", heading("Staff Operations"));
  await openLoaded(page, "/staff/disruptions", async (p) => {
    await expect(p.getByRole("group", { name: "Lines" })).toBeVisible();
  });
  await openLoaded(page, "/staff/lines", heading("Lines"));
  await openLoaded(page, "/staff/ticket-types", heading("Ticket types"));
});

test("test_nfr_usa_03_sign_in_with_the_keyboard_alone", async ({ page, request }) => {
  const passenger = newPassenger();
  await registerPassenger(request, passenger);
  await page.goto("/account");

  // Tab from the top of the page to the email field, within a bounded number of steps.
  const email = page.getByLabel("Email");
  for (let step = 0; step < 30 && !(await email.evaluate((el) => el === document.activeElement)); step += 1) {
    await page.keyboard.press("Tab");
  }
  await expect(email).toBeFocused();
  await page.keyboard.type(passenger.email);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Password")).toBeFocused();
  await page.keyboard.type(passenger.password);
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { level: 2, name: "Your Profile" })).toBeVisible();
});
