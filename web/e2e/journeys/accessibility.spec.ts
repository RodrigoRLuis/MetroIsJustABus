import { expect, test, type Locator, type Page } from "@playwright/test";
import {
  newPassenger,
  registerPassenger,
  runId,
  seedNetwork,
  staffCredentials,
  StaffApi,
  type SeededNetwork,
} from "../support/api";
import { expectNoAxeViolations, revealInList, signIn } from "../support/ui";

// Basic WCAG 2.1 AA on the deployed app (NFR-USA-03, TD-005): axe checks every main screen once its content has
// loaded, and the sign-in and purchase paths are used with the keyboard alone. Keyboard use of the other screens
// is not driven here: axe checks their names, roles and focusable controls (proposal, Out of scope).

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

/** Presses Tab until `target` has the focus, failing after `maxSteps` presses. */
async function tabTo(page: Page, target: Locator, maxSteps: number) {
  for (let step = 0; step < maxSteps && !(await target.evaluate((el) => el === document.activeElement)); step += 1) {
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}

const heading = (name: string) => async (page: Page) =>
  expect(page.getByRole("heading", { level: 2, name, exact: true })).toBeVisible();

// Every screen is checked in both themes. Emulating the system setting exercises the default System choice that
// most visitors get (redesign-web-shell TD-009).
for (const colorScheme of ["light", "dark"] as const) {
  test.describe(`${colorScheme} theme`, () => {
    test.use({ colorScheme });

    test("test_nfr_usa_03_visitor_screens_pass_axe", async ({ page }) => {
      await openLoaded(page, "/", heading("Welcome to MetroIsJustABus"));
      await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
      await openLoaded(page, "/lines", async (p) => {
        await revealInList(p, p.getByRole("link", { name: network.lineName, exact: true }));
      });
      await openLoaded(page, "/stops", async (p) => {
        await expect(p.getByRole("searchbox", { name: "Search stops by name" })).toBeVisible();
        await revealInList(p, p.getByRole("link", { name: network.stopNames[0], exact: true }));
      });
      await openLoaded(page, `/lines/${network.lineId}`, async (p) => {
        // The timetable itself, not the "Schedule" section: both are regions with that name once it loads.
        await expect(p.getByRole("columnheader", { name: "Trip 1", exact: true })).toBeVisible();
      });
      await openLoaded(page, "/disruptions", heading("Disruptions"));
      await openLoaded(page, "/tickets", heading("Ticket types"));
      await openLoaded(page, "/account", heading("Account"));
      await openLoaded(page, "/staff", heading("Staff access required"));
      await openLoaded(page, "/status", async (p) => {
        await expect(p.getByTestId("status-notification")).toContainText("Operational");
      });
      // The open gear menu, with the language, the theme and System status (TD-002).
      await page.getByRole("button", { name: "Menu", exact: true }).click();
      await expect(page.getByRole("group", { name: "Language" })).toBeVisible();
      await expectNoAxeViolations(page);
    });

    test("test_nfr_usa_03_passenger_screens_pass_axe", async ({ page, request }) => {
      const passenger = newPassenger();
      await registerPassenger(request, passenger);
      await signIn(page, passenger);
      await expectNoAxeViolations(page);
      // The open account menu, with its links and theme choice.
      await page.getByRole("button", { name: /^Account menu/ }).click();
      await expect(page.getByRole("link", { name: "Subscriptions", exact: true })).toBeVisible();
      await expectNoAxeViolations(page);
      await openLoaded(page, "/", async (p) => {
        await expect(p.getByRole("region", { name: "My tickets" }).getByRole("link", { name: "All my tickets" })).toBeVisible();
      });
      await openLoaded(page, "/subscriptions", heading("Subscriptions"));
      await openLoaded(page, "/notifications", heading("Notifications"));
      await openLoaded(page, "/tickets/mine", heading("My tickets"));
    });

    test("test_nfr_usa_03_staff_screens_pass_axe", async ({ page }) => {
      await signIn(page, staffCredentials());
      await openLoaded(page, "/staff", heading("Staff Operations"));
      await openLoaded(page, "/staff/disruptions", async (p) => {
        await expect(p.getByRole("group", { name: "Lines" })).toBeVisible();
      });
      await openLoaded(page, "/staff/lines", heading("Lines"));
      // A staff table with a row's edit form open under it (TD-017).
      await openLoaded(page, "/staff/stops", async (p) => {
        await p.getByTestId("staff-stop").first().waitFor();
        await p.getByRole("button", { name: /^Edit / }).first().click();
        await expect(p.locator("[data-row-panel]").getByLabel("Latitude")).toBeVisible();
      });
      // System status, from the top bar menu, keeps the staff sections for staff.
      await openLoaded(page, "/status", async (p) => {
        await expect(p.getByRole("navigation", { name: "Staff sections" })).toBeVisible();
        await expect(p.getByTestId("status-core")).toContainText("Operational");
      });
      await openLoaded(page, "/staff/ticket-types", heading("Ticket types"));
      // Read only: a created staff account can never be deleted, so the journeys create none.
      await openLoaded(page, "/staff/accounts", async (p) => {
        await expect(p.getByTestId("staff-account").first()).toBeVisible();
      });
      // The network seeded above is audited this week, so the default period lists entries and their snapshots.
      await openLoaded(page, "/staff/audit", async (p) => {
        await expect(p.getByTestId("audit-entry").first()).toBeVisible();
      });
    });
  });
}

test("test_nfr_usa_03_sign_in_with_the_keyboard_alone", async ({ page, request }) => {
  const passenger = newPassenger();
  await registerPassenger(request, passenger);
  await page.goto("/account");

  const email = page.getByLabel("Email");
  await tabTo(page, email, 30);
  await page.keyboard.type(passenger.email);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  await page.keyboard.type(passenger.password);
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { level: 2, name: "Your Profile" })).toBeVisible();
});

test("test_nfr_usa_03_buy_a_ticket_with_the_keyboard_alone", async ({ page, request }) => {
  const typeName = `E2E ${runId()} keyboard`;
  await (await StaffApi.signIn(request)).createTicketType(typeName);
  const passenger = newPassenger();
  await registerPassenger(request, passenger);
  await signIn(page, passenger);

  // From the profile, reach Tickets through the primary navigation.
  const tickets = page
    .getByRole("navigation", { name: "Primary navigation" })
    .getByRole("link", { name: "Tickets", exact: true });
  await tabTo(page, tickets, 30);
  await page.keyboard.press("Enter");

  // Earlier runs leave their types on a reused stack, so the type may be past the first step of the list: Show more,
  // pressed with the keyboard, reveals it and moves the focus to the first item it revealed (TD-011).
  const buy = page.getByRole("button", { name: `Buy ${typeName}` });
  const more = page.getByRole("button", { name: /^Show more/ });
  await expect(buy.or(more).first()).toBeVisible();
  if ((await buy.count()) === 0) {
    await tabTo(page, more.first(), 300);
    for (let press = 0; press < 100 && (await buy.count()) === 0; press += 1) {
      await page.keyboard.press("Enter");
      if ((await buy.count()) === 0) {
        await tabTo(page, more.first(), 300);
      }
    }
  }
  await tabTo(page, buy, 300);
  await page.keyboard.press("Enter");
  const confirm = page.getByRole("group", { name: `Buy ${typeName}` });
  await expect(confirm.getByRole("button", { name: "Confirm payment" })).toBeFocused();
  await page.keyboard.press("Enter");

  await expect(page.getByText("Ticket purchased. You can find it under My tickets.")).toBeVisible();
  // The confirmation is gone, so the focus starts again from the top of the page: Tab reaches the My tickets tab
  // (redesign-web-shell TD-010).
  await tabTo(page, page.getByRole("navigation", { name: "Buy or see tickets" }).getByRole("link", { name: "My tickets" }), 60);
  await page.keyboard.press("Enter");
  const mine = page.getByRole("region", { name: "My tickets" });
  await expect(mine.getByTestId("ticket").filter({ hasText: typeName })).toHaveCount(1);
});
