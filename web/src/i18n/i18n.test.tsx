import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { en } from "./en";
import { pt } from "./pt";
import { I18nProvider } from "./index";
import { openAppMenu } from "../test/appMenu";

describe("i18n translations", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
  });

  it("test_nfr_usa_04_language_switching", async () => {
    expect(Object.keys(pt).sort()).toEqual(Object.keys(en).sort());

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

    expect(document.documentElement.lang).toBe("en");
    expect(screen.getByRole("link", { name: en["nav.lines"] })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: en["page.home.title"] })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en["nav.signIn"] })).toBeInTheDocument();

    // The language switch is in the top bar menu, for visitors too.
    const menu = openAppMenu();
    fireEvent.click(within(menu).getByRole("button", { name: en["lang.pt"] }));

    expect(document.documentElement.lang).toBe("pt");
    expect(within(menu).getByRole("button", { name: pt["lang.pt"] })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("link", { name: pt["nav.lines"] })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: pt["page.home.title"] })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: pt["nav.signIn"] })).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: pt["status.title"] })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: pt["theme.dark"] })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(pt["home.disruptions.none"])).toBeInTheDocument());
  });
});
