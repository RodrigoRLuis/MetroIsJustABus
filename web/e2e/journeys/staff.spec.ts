import { expect, test } from "@playwright/test";
import { runId, seedNetwork, staffCredentials, StaffApi, type SeededNetwork } from "../support/api";
import { signIn } from "../support/ui";

// Staff disruption management on the deployed stack (NFR-TST-03, TD-001).

/** "yyyy-mm-ddThh:mm" in Lisbon, the value a datetime-local field of the staff forms takes. */
function lisbonLocal(date: Date): string {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/Lisbon",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(date)
      .map((part) => [part.type, part.value])
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

test.describe("staff journeys", () => {
  let network: SeededNetwork;

  test.beforeAll(async ({ request }) => {
    network = await seedNetwork(await StaffApi.signIn(request));
  });

  test("test_nfr_tst_03_fr_dis_01_staff_previews_registers_and_resolves_a_disruption", async ({ page }) => {
    const description = `E2E ${runId()}: no service after a road collapse.`;
    // The window opens now, so the disruption is in effect and can be resolved, and covers the next two days,
    // so it holds trips at any time of the run.
    const startsAt = new Date();
    const endsAt = new Date(startsAt.getTime() + 2 * 24 * 3600 * 1000);

    await signIn(page, staffCredentials());
    // Only a staff account has Operations in the primary navigation (FR-ACC-04, redesign-web-shell TD-017).
    await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: "Operations" }).click();
    await expect(page.getByRole("heading", { level: 2, name: "Staff Operations" })).toBeVisible();
    await page.getByRole("navigation", { name: "Staff sections" }).getByRole("link", { name: "Disruptions" }).click();

    const form = page.getByRole("region", { name: "Register a disruption" });
    await form.getByRole("group", { name: "Lines" }).getByLabel(`${network.lineCode} ${network.lineName}`).check();
    await form.getByLabel("Description for passengers").fill(description);
    await form.getByLabel("Starts (Lisbon time)").fill(lisbonLocal(startsAt));
    await form.getByLabel("Ends (Lisbon time, optional)").fill(lisbonLocal(endsAt));

    await form.getByRole("button", { name: "Preview affected trips" }).click();
    // The seeded line runs at least one trip in the window.
    await expect(form.getByText(/It would affect: 1 lines, \d+ stops, [1-9]\d* trips/)).toBeVisible();
    await form.getByRole("button", { name: "Register disruption" }).click();
    await expect(page.getByText("Disruption registered.")).toBeVisible();

    // The list shows it; its page resolves it (FR-DIS-02).
    const item = page.getByTestId("staff-disruption").filter({ hasText: description });
    await expect(item).toHaveCount(1);
    await item.getByRole("link").click();
    await page.getByRole("button", { name: "Resolve" }).click();
    await page.getByRole("group", { name: "Resolve" }).getByRole("button", { name: "Resolve" }).click();
    await expect(page.getByText("Disruption resolved.")).toBeVisible();
    await expect(page.getByText("This disruption is closed and can no longer be changed.")).toBeVisible();
  });

  test("test_nfr_tst_03_fr_acc_04_passenger_area_hides_staff_operations", async ({ page }) => {
    // A visitor who opens a staff address directly gets the access notice, not the staff screens.
    await page.goto("/staff/disruptions");
    await expect(page.getByRole("heading", { name: "Staff access required" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Register disruption" })).toHaveCount(0);
  });
});
