import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import type { Credentials } from "./api";

/** Signs in through the Account page, as a person would. */
export async function signIn(page: Page, credentials: Credentials) {
  await page.goto("/account");
  await page.getByRole("tab", { name: "Sign in" }).click();
  await page.getByLabel("Email").fill(credentials.email);
  await page.getByLabel("Password").fill(credentials.password);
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

/** Opens the signed-in account menu and follows one of its links: Settings, Subscriptions or Staff operations. */
export async function openFromAccountMenu(page: Page, linkName: string) {
  await page.getByRole("button", { name: /^Account menu/ }).click();
  await page.getByRole("link", { name: linkName, exact: true }).click();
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
