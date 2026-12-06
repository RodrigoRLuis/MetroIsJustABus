import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { createServiceClients } from "./api/services";
import { SESSION_STORAGE_KEY } from "./auth/AuthContext";
import { I18nProvider } from "./i18n";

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

describe("App shell, routing, role gating, and graceful degradation", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
    window.sessionStorage.clear();
  });

  it("test_nfr_usa_01_responsive_shell_and_area_routing", async () => {
    const fetchMock = makeHealthyFetch();
    const clients = createServiceClients({
      coreBaseUrl: "http://core",
      ticketingBaseUrl: "http://ticketing",
      notificationBaseUrl: "http://notification",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <I18nProvider>
        <App clients={clients} nowSeconds={clock} />
      </I18nProvider>
    );

    expect(screen.getByTestId("area-badge")).toHaveTextContent("Passenger");
    expect(
      screen.getByRole("heading", { level: 2, name: /Welcome to MetroIsJustABus/i })
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Account" }));
    expect(
      screen.getByRole("heading", { level: 2, name: /Passenger Account/i })
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId("status-core")).toHaveTextContent("Operational");
      expect(screen.getByTestId("status-ticketing")).toHaveTextContent("Operational");
      expect(screen.getByTestId("status-notification")).toHaveTextContent("Operational");
    });
    expect(screen.queryByTestId("degraded-banner")).not.toBeInTheDocument();
  });

  it("test_fr_acc_04_staff_route_gating", async () => {
    const fetchMock = makeHealthyFetch();
    const clients = createServiceClients({
      coreBaseUrl: "http://core",
      ticketingBaseUrl: "http://ticketing",
      notificationBaseUrl: "http://notification",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    // Unauthenticated user cannot see Staff nav link and sees denied view on /staff
    window.history.pushState({}, "", "/staff");
    const { unmount } = render(
      <I18nProvider>
        <App clients={clients} nowSeconds={clock} />
      </I18nProvider>
    );
    expect(screen.queryByRole("link", { name: "Staff" })).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Staff access required" })
    ).toBeInTheDocument();
    unmount();

    // Passenger role cannot access /staff
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    const { unmount: unmountPassenger } = render(
      <I18nProvider>
        <App clients={clients} nowSeconds={clock} />
      </I18nProvider>
    );
    expect(screen.queryByRole("link", { name: "Staff" })).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Staff access required" })
    ).toBeInTheDocument();
    unmountPassenger();

    // Staff role sees Staff nav link and Staff Operations view
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("staff"));
    render(
      <I18nProvider>
        <App clients={clients} nowSeconds={clock} />
      </I18nProvider>
    );
    expect(screen.getByRole("link", { name: "Staff" })).toBeInTheDocument();
    expect(screen.getByTestId("area-badge")).toHaveTextContent("Staff Operations");
    expect(
      screen.getByRole("heading", { level: 2, name: "Staff Operations" })
    ).toBeInTheDocument();
  });

  it("test_nfr_avl_03_degraded_banner_renders_with_correlation_id", async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const target = String(url);
      if (target.startsWith("http://notification")) {
        return new Response(
          JSON.stringify({
            error: {
              code: "NOTIFICATION_UNAVAILABLE",
              message: "Down",
              correlation_id: "cid-banner-99",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        );
      }
      const component = target.startsWith("http://core") ? "core" : "ticketing";
      return new Response(JSON.stringify({ status: "ready", component }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const clients = createServiceClients({
      coreBaseUrl: "http://core",
      ticketingBaseUrl: "http://ticketing",
      notificationBaseUrl: "http://notification",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <I18nProvider>
        <App clients={clients} nowSeconds={clock} />
      </I18nProvider>
    );

    const banner = await screen.findByTestId("degraded-banner");
    expect(banner).toHaveTextContent("NOTIFICATION_UNAVAILABLE");
    expect(banner).toHaveTextContent("cid-banner-99");
    expect(screen.getByTestId("status-core")).toHaveTextContent("Operational");
    expect(screen.getByTestId("status-ticketing")).toHaveTextContent("Operational");
    expect(screen.getByTestId("status-notification")).toHaveTextContent("Service unavailable");
  });
});
