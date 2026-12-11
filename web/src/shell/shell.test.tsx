import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { json } from "../test/networkFixtures";
import { notificationFetch, renderAt } from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";
import { badgeText, initials, logoSource, needsAccount } from "./Shell";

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

    // The gear beside Sign in holds the language, the theme and System status, but no account items (TD-002).
    const gear = screen.getByRole("button", { name: "Menu" });
    expect(gear).toHaveAttribute("aria-expanded", "false");
    expect(signIn.compareDocumentPosition(gear) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.click(gear);
    const panel = document.getElementById(gear.getAttribute("aria-controls")!)!;
    expect(within(panel).queryAllByRole("link").map((link) => link.textContent)).toEqual(["System status"]);
    expect(within(panel).getByRole("group", { name: "Language" })).toBeInTheDocument();
    expect(within(panel).getByRole("group", { name: "Theme" })).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    // The footer holds only the logo's notice, the settings being in this menu (TD-008, TD-013).
    const footer = screen.getByRole("contentinfo");
    // The owner's wording may change; the facts it must state are checked.
    expect(footer).toHaveTextContent(/^Disclaimer:/);
    for (const fact of ["academic project", "University of Coimbra", "not a real transport service", "artificial intelligence", "parody", "not affiliated with", "Metro Mondego"]) {
      expect(footer).toHaveTextContent(fact);
    }
    expect(within(footer).queryAllByRole("button")).toHaveLength(0);
    expect(within(footer).queryAllByRole("link")).toHaveLength(0);

    // A language or theme choice applies at once and leaves the menu open.
    fireEvent.click(within(panel).getByRole("button", { name: "PT" }));
    expect(document.documentElement.lang).toBe("pt");
    expect(gear).toHaveAttribute("aria-expanded", "true");
    expect(within(panel).getByRole("link", { name: "Estado do sistema" })).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "EN" }));
    fireEvent.click(within(panel).getByRole("button", { name: "Dark" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(gear).toHaveAttribute("aria-expanded", "true");

    fireEvent.click(within(panel).getByRole("link", { name: "System status" }));
    expect(gear).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("heading", { level: 2, name: "System status" })).toBeInTheDocument();

    fireEvent.click(signIn);
    expect(screen.getByRole("heading", { level: 2, name: "Account" })).toBeInTheDocument();
  });

  it("test_fr_acc_03_passenger_account_menu", async () => {
    renderAt("/lines", withAccount("Ana Maria Silva", "passenger"), passenger);

    const avatar = await screen.findByRole("button", { name: "Account menu for Ana Maria Silva" });
    expect(avatar).toHaveTextContent("AM");
    expect(avatar).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "Account Settings" })).not.toBeInTheDocument();

    fireEvent.click(avatar);
    expect(avatar).toHaveAttribute("aria-expanded", "true");
    expect(panelLinks()).toEqual(["Account Settings", "Subscriptions", "System status"]);
    const panel = document.getElementById(avatar.getAttribute("aria-controls")!)!;
    expect(within(panel).getByRole("group", { name: "Language" })).toBeInTheDocument();
    expect(within(panel).getByRole("group", { name: "Theme" })).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    // A choice navigates and closes the menu.
    fireEvent.click(within(panel).getByRole("link", { name: "Account Settings" }));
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
    // The staff area is in the primary navigation, so the menu does not repeat it (TD-017).
    expect(panelLinks()).toEqual(["Account Settings", "System status"]);
    fireEvent.click(screen.getByRole("link", { name: "Operations" }));
    expect(screen.getByRole("heading", { level: 2, name: "Staff Operations" })).toBeInTheDocument();
    // System status is in this menu for everyone, so the staff sections hold the twelve staff screens.
    const sections = screen.getByRole("navigation", { name: "Staff sections" });
    expect(within(sections).getAllByRole("link")).toHaveLength(12);
    expect(sections).toHaveTextContent("Staff accounts");
    expect(sections).not.toHaveTextContent("System status");
  });

  it("test_fr_acc_02_sign_out_leaves_account_only_screens", async () => {
    renderAt("/staff/stops", withAccount("Rui", "staff"), staff);
    const avatar = await screen.findByRole("button", { name: "Account menu for Rui" });
    fireEvent.click(avatar);
    const panel = document.getElementById(avatar.getAttribute("aria-controls")!)!;
    fireEvent.click(within(panel).getByRole("button", { name: "Sign out" }));
    // Home, not the staff area's refusal (TD-021).
    expect(window.location.pathname).toBe("/");
    expect(screen.getByRole("heading", { name: "Welcome to MetroIsJustABus" })).toBeInTheDocument();
    expect(screen.queryByText("Staff access required")).not.toBeInTheDocument();
  });

  it("test_fr_acc_02_needs_account_screens", () => {
    for (const path of ["/staff", "/staff/lines", "/subscriptions", "/notifications"]) {
      expect(needsAccount(path)).toBe(true);
    }
    for (const path of ["/", "/lines", "/stops/abc", "/tickets", "/tickets/mine", "/account", "/staffing"]) {
      expect(needsAccount(path)).toBe(false);
    }
  });

  it("test_nfr_usa_03_account_menu_keyboard_and_outside_press", async () => {
    renderAt("/lines", withAccount("Ana", "passenger"), passenger);
    const avatar = await menuButton();
    const panel = () => document.getElementById(avatar.getAttribute("aria-controls")!)!;

    // Closed, the panel is hidden from everyone, assistive technology included.
    expect(panel()).not.toBeVisible();

    fireEvent.click(avatar);
    expect(panel()).toBeVisible();
    within(panel()).getByRole("link", { name: "Account Settings" }).focus();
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

  it("test_nfr_usa_03_logo_follows_theme", () => {
    renderAt("/lines", notificationFetch());

    // One image names the link home, in the version for the theme in use (TD-013).
    const home = screen.getByRole("link", { name: "MetroIsJustABus" });
    const logo = within(home).getByRole("img", { name: "MetroIsJustABus" });
    expect(within(home).getAllByRole("img")).toHaveLength(1);
    expect(logo).toHaveAttribute("height", "72");
    expect(logo).toHaveAttribute("width", "131");

    const panel = () => document.getElementById(screen.getByRole("button", { name: "Menu" }).getAttribute("aria-controls")!)!;
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    fireEvent.click(within(panel()).getByRole("button", { name: "Light" }));
    expect(within(home).getByRole("img")).toHaveAttribute("src", "/brand/logo-light.svg");
    fireEvent.click(within(panel()).getByRole("button", { name: "Dark" }));
    expect(within(home).getByRole("img")).toHaveAttribute("src", "/brand/logo-dark.svg");
    fireEvent.click(within(panel()).getByRole("button", { name: "System" }));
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

  it("test_nfr_usa_03_logo_svgs_are_safe_and_need_no_font", () => {
    // Each version is a file in web/public/brand: a vector with its lettering as outlines, so it looks the same
    // without the font, and nothing that runs or loads anything else (TD-013).
    const brand = resolve(__dirname, "../../public/brand");
    for (const theme of ["light", "dark"] as const) {
      const { src } = logoSource(theme);
      const svg = readFileSync(resolve(brand, src.replace("/brand/", "")), "utf8");
      expect(svg).toMatch(/<svg[^>]*viewBox="0 0 800 440"/);
      expect(svg).not.toMatch(/<text|<script|<image|<foreignObject|\son\w+=|href=/i);
    }
  });

  it("test_nfr_usa_01_top_bar_compacts_on_scroll_down", () => {
    renderAt("/lines", notificationFetch());
    const bar = screen.getByRole("banner");
    const scrollTo = (y: number) =>
      act(() => {
        Object.defineProperty(window, "scrollY", { value: y, configurable: true, writable: true });
        window.dispatchEvent(new Event("scroll"));
      });
    const compact = () => bar.classList.contains("top-bar--compact");

    // Prominent at the top; compact after 32 px down, not before (TD-013).
    expect(compact()).toBe(false);
    scrollTo(20);
    scrollTo(30);
    expect(compact()).toBe(false);
    scrollTo(52);
    expect(compact()).toBe(true);
    // Prominent again after 32 px up; a move the other way starts the count again.
    scrollTo(40);
    scrollTo(45);
    scrollTo(25);
    scrollTo(15);
    expect(compact()).toBe(true);
    scrollTo(12);
    expect(compact()).toBe(false);
    scrollTo(300);
    expect(compact()).toBe(true);
    scrollTo(260);
    expect(compact()).toBe(false);
    // At the top it is prominent at once.
    scrollTo(400);
    expect(compact()).toBe(true);
    scrollTo(0);
    expect(compact()).toBe(false);
    // Reaching the top restores it even after less than 32 px up.
    scrollTo(33);
    expect(compact()).toBe(true);
    scrollTo(15);
    expect(compact()).toBe(true);
    scrollTo(5);
    expect(compact()).toBe(false);
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true, writable: true });
  });
});
