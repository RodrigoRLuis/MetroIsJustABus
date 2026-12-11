import AxeBuilder from "@axe-core/playwright";
import { expect, type Locator, type Page } from "@playwright/test";
import type { Credentials } from "./api";

/** Signs in through the Account page, as a person would. */
export async function signIn(page: Page, credentials: Credentials) {
  await page.goto("/account");
  await page.getByRole("tab", { name: "Sign in" }).click();
  await page.getByLabel("Email").fill(credentials.email);
  // Exact: the field's "Show password" button would match the word too (redesign-web-shell TD-018).
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Your Profile" })).toBeVisible();
}

/** Moves within the app without reloading it, so the session held in memory and sessionStorage stays. */
export async function goTo(page: Page, linkName: string) {
  await page
    .getByRole("navigation", { name: "Primary navigation" })
    .getByRole("link", { name: linkName, exact: true })
    .click();
}

/** Opens the signed-in account menu and follows one of its links: Account Settings or Subscriptions. */
export async function openFromAccountMenu(page: Page, linkName: string) {
  await page.getByRole("button", { name: /^Account menu/ }).click();
  await page.getByRole("link", { name: linkName, exact: true }).click();
}

/**
 * Presses "Show more" until the target is on the page (redesign-web-shell TD-011). Earlier runs leave their lines and
 * ticket types on a reused stack, so this run's item may be past the first step of the list.
 */
export async function revealInList(page: Page, target: Locator, maxPresses = 100) {
  const more = page.getByRole("button", { name: /^Show more/ });
  // Wait for the list to load: either the item or the button shows.
  await expect(target.or(more).first()).toBeVisible();
  for (let press = 0; press < maxPresses && (await target.count()) === 0 && (await more.count()) > 0; press += 1) {
    await more.first().click();
  }
  await expect(target).toBeVisible();
}

/** Searches a list from its search form (redesign-web-shell TD-014), so the item is found however long the list. */
export async function searchList(page: Page, label: string, query: string) {
  await page.getByRole("searchbox", { name: label }).fill(query);
  await page.getByRole("search").getByRole("button", { name: "Search" }).click();
}

/** Follows the passenger's notification bell, whatever its unread count says. */
export async function openNotifications(page: Page) {
  await page.getByRole("link", { name: /^Notifications/ }).click();
}

/**
 * Fails on any WCAG 2.0/2.1 A or AA violation axe finds on the page as it stands (NFR-USA-03, TD-005). The
 * message lists each rule and the elements it flagged, so a failure names what to fix.
 */
export async function expectNoAxeViolations(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const report = results.violations.map(
    (violation) =>
      `${violation.id} (${violation.impact}): ${violation.help}\n` +
      violation.nodes.map((node) => `  - ${node.target.join(" ")}`).join("\n")
  );
  expect(report, report.join("\n")).toEqual([]);
}
