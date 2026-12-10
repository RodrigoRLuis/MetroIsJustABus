import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { json } from "../test/networkFixtures";
import { notificationFetch, renderAt } from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";
import { badgeText, initials } from "./Shell";

const passenger = tokenFor(PASSENGER_ID);
const staff = tokenFor(STAFF_ID, "staff");

/** The notification double, with core's `/accounts/me` answering this account. */
function withAccount(displayName: string, role: "passenger" | "staff") {
  const base = notificationFetch();
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    String(input).endsWith("/api/v1/accounts/me")
      ? json({
          account_id: role === "staff" ? STAFF_ID : PASSENGER_ID,
          email: "ana.silva@example.org",
          display_name: displayName,
          role,
          created_at: "2026-11-01T10:00:00Z",
        })
      : base(input, init)
  );
  return Object.assign(fetchMock, { store: base.store });
}

const menuButton = () => screen.findByRole("button", { name: /^Account menu/ });
const panelLinks = () =>
  within(document.getElementById(screen.getByRole("button", { name: /^Account menu/ }).getAttribute("aria-controls")!)!)
    .queryAllByRole("link")
    .map((link) => link.textContent);

describe("Top bar account control", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_acc_02_visitor_sees_sign_in", () => {
    renderAt("/lines", notificationFetch());

    const signIn = screen.getByRole("link", { name: "Sign in" });
    expect(signIn).toHaveAttribute("href", "/account");
    expect(screen.queryByRole("button", { name: /^Account menu/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Notifications/ })).not.toBeInTheDocument();

    fireEvent.click(signIn);
    expect(screen.getByRole("heading", { level: 2, name: "Passenger Account" })).toBeInTheDocument();
  });

  it("test_fr_acc_03_passenger_account_menu", async () => {
    renderAt("/lines", withAccount("Ana Maria Silva", "passenger"), passenger);

    const avatar = await screen.findByRole("button", { name: "Account menu for Ana Maria Silva" });
    expect(avatar).toHaveTextContent("AM");
    expect(avatar).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "Settings" })).not.toBeInTheDocument();

    fireEvent.click(avatar);
    expect(avatar).toHaveAttribute("aria-expanded", "true");
    expect(panelLinks()).toEqual(["Settings", "Subscriptions"]);
    const panel = document.getElementById(avatar.getAttribute("aria-controls")!)!;
    expect(within(panel).getByRole("group", { name: "Theme" })).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    // A choice navigates and closes the menu.
    fireEvent.click(within(panel).getByRole("link", { name: "Settings" }));
    expect(avatar).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("heading", { level: 2, name: "Your Profile" })).toBeInTheDocument();

    // Sign out ends the session; Sign in takes the avatar's place.
    fireEvent.click(avatar);
    fireEvent.click(within(panel).getByRole("button", { name: "Sign out" }));
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Account menu/ })).not.toBeInTheDocument();
  });

  it("test_fr_acc_02_staff_account_menu", async () => {
    renderAt("/", withAccount("Rui", "staff"), staff);

    const avatar = await screen.findByRole("button", { name: "Account menu for Rui" });
    expect(avatar).toHaveTextContent("R");
    // No bell for staff (TD-003).
    expect(screen.queryByRole("link", { name: /^Notifications/ })).not.toBeInTheDocument();

    fireEvent.click(avatar);
    expect(panelLinks()).toEqual(["Settings", "Staff operations"]);
    fireEvent.click(screen.getByRole("link", { name: "Staff operations" }));
    expect(screen.getByRole("heading", { level: 2, name: "Staff Operations" })).toBeInTheDocument();
    // The staff area links the System status screen.
    expect(screen.getByRole("navigation", { name: "Staff sections" })).toHaveTextContent("System status");
  });

  it("test_nfr_usa_03_account_menu_keyboard_and_outside_press", async () => {
    renderAt("/lines", withAccount("Ana", "passenger"), passenger);
    const avatar = await menuButton();
    const panel = () => document.getElementById(avatar.getAttribute("aria-controls")!)!;

    // Closed, the panel is hidden from everyone, assistive technology included.
    expect(panel()).not.toBeVisible();

    fireEvent.click(avatar);
    expect(panel()).toBeVisible();
    within(panel()).getByRole("link", { name: "Settings" }).focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(avatar).toHaveAttribute("aria-expanded", "false");
    expect(panel()).not.toBeVisible();
    expect(avatar).toHaveFocus();

    // Escape with the focus already outside the menu closes it but leaves the focus where it is.
    fireEvent.click(avatar);
    const search = screen.getAllByRole("link")[0];
    search.focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(avatar).toHaveAttribute("aria-expanded", "false");
    expect(search).toHaveFocus();

    // Another key leaves it open.
    fireEvent.click(avatar);
    fireEvent.keyDown(document, { key: "Tab" });
    expect(avatar).toHaveAttribute("aria-expanded", "true");

    // A press inside keeps it open; a press outside closes it.
    fireEvent.pointerDown(within(panel()).getByRole("group", { name: "Theme" }));
    expect(avatar).toHaveAttribute("aria-expanded", "true");
    fireEvent.pointerDown(screen.getByRole("main"));
    expect(avatar).toHaveAttribute("aria-expanded", "false");

    // Pressing the avatar again toggles it closed.
    fireEvent.click(avatar);
    fireEvent.click(avatar);
    expect(avatar).toHaveAttribute("aria-expanded", "false");
  });

  it("test_fr_acc_03_avatar_initials", async () => {
    expect(initials("Ana Maria Silva", "a@example.org")).toBe("AM");
    expect(initials("  ana   ", "a@example.org")).toBe("A");
    expect(initials("Élio Ñúñez")).toBe("ÉÑ");
    // Whole characters, not UTF-16 halves.
    expect(initials("😀 Smile")).toBe("😀S");
    expect(initials("", "zoe@example.org")).toBe("Z");
    expect(initials("   ", "")).toBe("");
    expect(initials(null, null)).toBe("");

    // Without a name the avatar keeps a name for screen readers.
    renderAt("/lines", withAccount("", "passenger"), passenger);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Account menu for ana.silva@example.org" })).toHaveTextContent("A")
    );
  });

  it("test_fr_not_02_badge_text_caps_at_nine", () => {
    expect(badgeText(1)).toBe("1");
    expect(badgeText(9)).toBe("9");
    expect(badgeText(10)).toBe("9+");
  });
});
