import { expect, test } from "@playwright/test";
import { newPassenger, registerPassenger, runId, seedNetwork, StaffApi, type SeededNetwork } from "../support/api";
import { goTo, openNotifications, revealInList, searchList, signIn } from "../support/ui";

// Passenger journeys on the deployed stack (NFR-TST-03, TD-001). Each test sets up its own data through the
// staff API and drives the screens the way a passenger does.

const DAY_MS = 24 * 3600 * 1000;

test.describe("passenger journeys", () => {
  let network: SeededNetwork;

  test.beforeAll(async ({ request }) => {
    network = await seedNetwork(await StaffApi.signIn(request));
  });

  test("test_nfr_tst_03_fr_inf_01_visitor_consults_line_stops_and_disruption", async ({ page, request }) => {
    const staff = await StaffApi.signIn(request);
    const description = `E2E ${runId()}: line closed for works.`;
    const now = Date.now();
    await staff.registerLineCancellation(network.lineId, description, new Date(now), new Date(now + 2 * DAY_MS));

    await page.goto("/");
    await goTo(page, "Lines & Stops");
    // Found by its code from the search form; the line's name is the link in its row (TD-014).
    await searchList(page, "Search lines by code or name", network.lineCode);
    const lineLink = page.getByRole("link", { name: network.lineName, exact: true });
    await expect(lineLink).toBeVisible();
    // The line table marks the line as disrupted (FR-DIS-04).
    await expect(lineLink.locator("xpath=ancestor::tr").getByTestId("disruption-badge")).toBeVisible();
    await lineLink.click();

    await expect(page.getByRole("heading", { level: 2, name: `${network.lineCode} ${network.lineName}` })).toBeVisible();
    // Stops in their order on the line (FR-INF-02).
    const stops = page.getByRole("list").filter({ has: page.getByRole("link", { name: network.stopNames[0] }) });
    await expect(stops.getByRole("listitem")).toHaveText(network.stopNames.map((name) => new RegExp(name)));

    await goTo(page, "Disruptions");
    await expect(page.getByText(description)).toBeVisible();
  });

  test("test_nfr_tst_03_fr_tkt_03_passenger_registers_and_buys_a_ticket", async ({ page, request }) => {
    const staff = await StaffApi.signIn(request);
    const typeName = `E2E ${runId()} single`;
    await staff.createTicketType(typeName);
    const passenger = newPassenger();

    // Registration through the form (FR-ACC-01).
    await page.goto("/account");
    await page.getByRole("tab", { name: "Create account" }).click();
    await page.getByLabel("Email").fill(passenger.email);
    await page.getByLabel("Display name").fill(passenger.displayName);
    // The label also holds the length hint; the show button and the repeat field start otherwise (TD-018).
    await page.getByLabel(/^Password/).fill(passenger.password);
    await page.getByLabel("Repeat the password").fill(passenger.password);
    await page.getByRole("button", { name: "Create account", exact: true }).click();
    await expect(page.getByText("Account created. You can now sign in with your credentials.")).toBeVisible();

    await signIn(page, passenger);
    await goTo(page, "Tickets");
    const buy = page.getByRole("button", { name: `Buy ${typeName}` });
    await revealInList(page, buy);
    await buy.click();
    const confirm = page.getByRole("group", { name: `Buy ${typeName}` });
    await expect(confirm).toContainText("Payment is simulated");
    await confirm.getByRole("button", { name: "Confirm payment" }).click();

    await expect(page.getByText("Ticket purchased. You can find it under My tickets.")).toBeVisible();
    // The ticket shows in the passenger's own list, on the My tickets tab (FR-TKT-06, redesign-web-shell TD-010).
    await page.getByRole("navigation", { name: "Buy or see tickets" }).getByRole("link", { name: "My tickets" }).click();
    const mine = page.getByRole("region", { name: "My tickets" });
    await expect(mine.getByTestId("ticket").filter({ hasText: typeName })).toHaveCount(1);
  });

  test("test_nfr_tst_03_fr_sub_01_follower_is_notified_of_a_disruption", async ({ page, request }) => {
    const passenger = newPassenger();
    await registerPassenger(request, passenger);
    await signIn(page, passenger);

    await goTo(page, "Lines & Stops");
    const line = page.getByRole("link", { name: network.lineName, exact: true });
    await revealInList(page, line);
    await line.click();
    const follow = page.getByTestId("follow");
    await follow.getByRole("button", { name: "Follow this line" }).click();
    await expect(follow).toContainText("You follow this line and get notified about its changes.");

    // A change after the subscription goes through core's outbox, the broker and notification (FR-NOT-01).
    const staff = await StaffApi.signIn(request);
    const now = Date.now();
    await staff.registerLineCancellation(
      network.lineId,
      `E2E ${runId()}: line diverted for an event.`,
      new Date(now + DAY_MS),
      new Date(now + 2 * DAY_MS)
    );

    // The bell's badge (redesign-web-shell TD-003, TD-004). Delivery is asynchronous and the badge polls once a
    // minute, so the page is reloaded until the unread notification shows on the bell.
    const bell = page.getByRole("link", { name: /^Notifications/ });
    await expect(async () => {
      await page.reload();
      await expect(bell).toHaveAccessibleName(/^Notifications, \d+ unread notifications?$/, { timeout: 2_000 });
    }).toPass({ timeout: 60_000 });

    // In-app history (FR-NOT-02, FR-NOT-06); opening it marks the notifications read and clears the badge.
    await openNotifications(page);
    const notification = page
      .getByTestId("notification")
      .filter({ hasText: "A new disruption affects something you follow." });
    await expect(async () => {
      await page.getByRole("button", { name: "Refresh" }).click();
      await expect(notification).toHaveCount(1, { timeout: 2_000 });
    }).toPass({ timeout: 30_000 });
    await expect(bell).toHaveAccessibleName("Notifications");
  });
});
