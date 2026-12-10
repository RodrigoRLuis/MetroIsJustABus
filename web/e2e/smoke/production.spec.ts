import { expect, test } from "@playwright/test";

// Read-only smoke check of a deployed stack, run on the production VM after each deploy (NFR-TST-03, TD-002).
// It creates no account and writes nothing: it only opens public screens and reads public endpoints.

test("test_nfr_tst_03_smoke_every_backend_answers_through_the_web_proxy", async ({ request }) => {
  for (const component of ["core", "ticketing", "notification"]) {
    const response = await request.get(`/api/${component}/health`);
    expect(response.status(), `${component} health`).toBe(200);
    expect(await response.json()).toMatchObject({ status: "ready" });
  }
});

test("test_nfr_tst_03_smoke_public_screens_load_their_data", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 2, name: "Welcome to MetroIsJustABus" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Quick actions" }).getByRole("link")).toHaveCount(3);
  // The home page's disruption block reaches core: its summaries or its empty message show, and no error notice.
  const homeDisruptions = page.getByRole("region", { name: "Disruptions in effect" });
  await expect(
    homeDisruptions
      .getByTestId("disruption-summary")
      .first()
      .or(homeDisruptions.getByText("No disruptions right now. All lines run as scheduled."))
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);

  // Each screen reaches its backend: its list or its empty message shows, and no error notice does.
  await page.goto("/lines");
  await expect(page.getByRole("heading", { level: 3, name: "Lines", exact: true })).toBeVisible();
  // A line's link to its own page, not just any list on the screen.
  const lineLink = page.getByRole("listitem").locator('a[href^="/lines/"]');
  await expect(lineLink.first().or(page.getByText("No lines are in service."))).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);

  await page.goto("/tickets");
  // A ticket type of the "Ticket types" list, not any level-3 heading on the screen.
  const ticketType = page.getByRole("region", { name: "Ticket types" }).getByRole("listitem");
  await expect(ticketType.first().or(page.getByText("No ticket types are on sale right now."))).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);

  await page.goto("/disruptions");
  await expect(
    page.getByTestId("disruption-summary").first().or(page.getByText("No active or upcoming disruptions."))
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
