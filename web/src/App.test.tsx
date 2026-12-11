import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { createServiceClients } from "./api/services";
import { SESSION_STORAGE_KEY } from "./auth/AuthContext";
import { I18nProvider } from "./i18n";
import { chooseInAppMenu } from "./test/appMenu";

// Fixed clock (config.yaml: no real clocks in tests); tokens expire 30 minutes after it.
const NOW = Date.UTC(2026, 11, 1, 12, 0, 0) / 1000;
const clock = () => NOW;

function makeJwt(role: "passenger" | "staff"): string {
  const encode = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const exp = NOW + 1800;
  return `${encode({ alg: "RS256", typ: "JWT" })}.${encode({
    sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
    role,
    exp,
  })}.signature`;
}

function makeHealthyFetch() {
  return vi.fn(async (url: RequestInfo | URL) => {
    const target = String(url);
    if (target.endsWith("/api/v1/accounts/me")) {
      return new Response(
        JSON.stringify({
          account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
          email: "staff@example.org",
          display_name: "Staff User",
          role: "staff",
          created_at: "2026-11-01T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    const component = target.includes("core")
      ? "core"
      : target.includes("ticketing")
        ? "ticketing"
        : "notification";
    return new Response(JSON.stringify({ status: "ready", component }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function renderApp(fetchMock: ReturnType<typeof vi.fn>) {
  const clients = createServiceClients({
    coreBaseUrl: "http://core",
    ticketingBaseUrl: "http://ticketing",
    notificationBaseUrl: "http://notification",
    fetchImpl: fetchMock as unknown as typeof fetch,
  });
  return render(
    <I18nProvider>
      <App clients={clients} nowSeconds={clock} />
    </I18nProvider>
  );
}

/** Health answers, with notification down: 503 NOTIFICATION_UNAVAILABLE on /health and on every API read. */
function notificationDownFetch() {
  return vi.fn(async (url: RequestInfo | URL) => {
    const target = String(url);
    if (target.startsWith("http://notification")) {
      return new Response(
        JSON.stringify({
          error: { code: "NOTIFICATION_UNAVAILABLE", message: "Down", correlation_id: "cid-banner-99" },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } }
      );
    }
    if (target.endsWith("/api/v1/disruptions")) {
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    }
    const component = target.startsWith("http://core") ? "core" : "ticketing";
    return new Response(JSON.stringify({ status: "ready", component }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("App shell, routing, role gating, and graceful degradation", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
    window.sessionStorage.clear();
  });

  it("test_nfr_usa_01_top_bar_and_primary_navigation", async () => {
    renderApp(makeHealthyFetch());

    expect(screen.getByRole("heading", { level: 2, name: /Welcome to MetroIsJustABus/i })).toBeInTheDocument();
    // Three sections in the primary navigation; no Home, Account, Subscriptions or Staff link there.
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Lines & Stops",
      "Disruptions",
      "Tickets",
    ]);
    expect(screen.queryByRole("link", { name: "Home" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("area-badge")).not.toBeInTheDocument();

    fireEvent.click(within(nav).getByRole("link", { name: "Disruptions" }));
    expect(screen.getByRole("heading", { level: 2, name: "Disruptions" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Disruptions" })).toHaveAttribute("aria-current", "page");

    // The app name links home.
    const home = screen.getByRole("link", { name: "MetroIsJustABus" });
    expect(home).toHaveAttribute("href", "/");
    fireEvent.click(home);
    expect(window.location.pathname).toBe("/");
    expect(screen.getByRole("heading", { level: 2, name: /Welcome to MetroIsJustABus/i })).toBeInTheDocument();
    expect(home).toHaveAttribute("aria-current", "page");
  });

  it("test_fr_acc_04_staff_route_gating", async () => {
    // A visitor sees no way into the staff area, and an access notice on /staff.
    window.history.pushState({}, "", "/staff");
    const { unmount } = renderApp(makeHealthyFetch());
    expect(screen.queryByRole("link", { name: "Operations" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    unmount();

    // A passenger neither: no Operations in the navigation, no staff link in the account menu.
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    const { unmount: unmountPassenger } = renderApp(makeHealthyFetch());
    fireEvent.click(screen.getByRole("button", { name: /^Account menu/ }));
    expect(screen.queryByRole("link", { name: "Operations" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /staff/i })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    unmountPassenger();

    // Staff reach the staff area from the primary navigation, after Tickets (redesign-web-shell TD-017).
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("staff"));
    window.history.pushState({}, "", "/");
    renderApp(makeHealthyFetch());
    const nav = await screen.findByRole("navigation", { name: "Primary navigation" });
    expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Lines & Stops",
      "Disruptions",
      "Tickets",
      "Operations",
    ]);
    fireEvent.click(within(nav).getByRole("link", { name: "Operations" }));
    expect(screen.getByRole("heading", { level: 2, name: "Staff Operations" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Operations" })).toHaveAttribute("aria-current", "page");

    // System status keeps the staff sections, with Operations still marked as the section.
    fireEvent.click(within(screen.getByRole("navigation", { name: "Staff sections" })).getByRole("link", { name: "System status" }));
    expect(screen.getByRole("heading", { level: 2, name: "System status" })).toBeInTheDocument();
    const status = within(screen.getByRole("navigation", { name: "Staff sections" })).getByRole("link", { name: "System status" });
    expect(status).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Operations" })).toHaveAttribute("aria-current", "true");
  });

  it("test_nfr_avl_03_status_screen_shows_backend_health", async () => {
    const fetchMock = notificationDownFetch();
    renderApp(fetchMock);

    // Linked from the top bar menu, for visitors too.
    chooseInAppMenu("System status", "link");
    expect(screen.getByRole("heading", { level: 2, name: "System status" })).toBeInTheDocument();

    await waitFor(() => expect(screen.getByTestId("status-notification")).toHaveTextContent("Service unavailable"));
    expect(screen.getByTestId("status-notification")).toHaveTextContent("NOTIFICATION_UNAVAILABLE");
    expect(screen.getByTestId("status-notification")).toHaveTextContent("cid-banner-99");
    expect(screen.getByTestId("status-core")).toHaveTextContent("Operational");
    expect(screen.getByTestId("status-ticketing")).toHaveTextContent("Operational");

    // Check again reads every backend's health again.
    const healthReads = () => fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/health")).length;
    // One read per backend, and the client's one retry of notification's failed GET.
    expect(healthReads()).toBe(4);
    // In the middle of the card (redesign-web-shell TD-015).
    expect(screen.getByRole("button", { name: "Check again" }).parentElement).toHaveClass("btn-row", "btn-row--center");
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(healthReads()).toBe(8));
  });

  it("test_nfr_avl_03_no_shell_banner", async () => {
    const fetchMock = notificationDownFetch();
    renderApp(fetchMock);

    // The home page reads core only for a visitor; notification being down shows nowhere.
    expect(await screen.findByText("No disruptions right now. All lines run as scheduled.")).toBeInTheDocument();
    expect(screen.queryByTestId("degraded-banner")).not.toBeInTheDocument();
    expect(screen.queryByText(/temporarily unavailable/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    // The shell no longer reads health on its own.
    expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/health"))).toHaveLength(0);
  });
});
