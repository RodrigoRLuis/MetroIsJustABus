import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { createServiceClients } from "./api/services";
import { I18nProvider } from "./i18n";

describe("App shell, routing, and graceful degradation", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
  });

  it("test_nfr_usa_01_responsive_shell_and_area_routing", async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const target = String(url);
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

    const clients = createServiceClients({
      coreBaseUrl: "http://core",
      ticketingBaseUrl: "http://ticketing",
      notificationBaseUrl: "http://notification",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <I18nProvider>
        <App clients={clients} />
      </I18nProvider>
    );

    expect(screen.getByTestId("area-badge")).toHaveTextContent("Passenger");
    expect(screen.getByRole("heading", { level: 2, name: /Welcome to MetroIsJustABus/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Staff" }));

    expect(screen.getByTestId("area-badge")).toHaveTextContent("Staff Operations");
    expect(screen.getByRole("heading", { level: 2, name: /Staff Operations/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId("status-core")).toHaveTextContent("Operational");
      expect(screen.getByTestId("status-ticketing")).toHaveTextContent("Operational");
      expect(screen.getByTestId("status-notification")).toHaveTextContent("Operational");
    });
    expect(screen.queryByTestId("degraded-banner")).not.toBeInTheDocument();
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
        <App clients={clients} />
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
