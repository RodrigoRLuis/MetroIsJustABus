import { fireEvent, within } from "@testing-library/react";

/** The top bar's menu button: the gear for visitors, the avatar once signed in (redesign-web-shell TD-002). */
export function appMenuButton(): HTMLElement {
  const button = document.querySelector<HTMLElement>(".account-menu > button[aria-controls]");
  if (!button) {
    throw new Error("The top bar menu button is not rendered");
  }
  return button;
}

/** Opens the menu if it is closed and returns its panel. */
export function openAppMenu(): HTMLElement {
  const button = appMenuButton();
  if (button.getAttribute("aria-expanded") !== "true") {
    fireEvent.click(button);
  }
  return document.getElementById(button.getAttribute("aria-controls")!)!;
}

/** Clicks a language or theme button (or a link, by role) inside the menu, opening it first. */
export function chooseInAppMenu(name: string | RegExp, role: "button" | "link" = "button"): void {
  fireEvent.click(within(openAppMenu()).getByRole(role, { name }));
}

/** Switches the interface to Portuguese through the menu. */
export function switchToPortuguese(): void {
  chooseInAppMenu("PT");
  // Leave the screen as the test found it, with the menu closed.
  const button = appMenuButton();
  if (button.getAttribute("aria-expanded") === "true") {
    fireEvent.click(button);
  }
}
