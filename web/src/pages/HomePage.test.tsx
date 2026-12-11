import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DISRUPTIONS, errorResponse, LINE_3 } from "../test/networkFixtures";
import { notificationFetch, renderAt, SUB_LINE, SUB_STOP } from "../test/notificationFixtures";
import { NEW_TICKET, PASSENGER_ID, STAFF_ID, TICKETS, tokenFor } from "../test/ticketFixtures";
import { disruptionsInEffect, usableTickets } from "./HomePage";

const passenger = tokenFor(PASSENGER_ID);

/** The fixtures' backends, with `down` paths answering 503 with a correlation id per host. */
function homeFetch(down: Record<string, boolean> = {}) {
  const base = notificationFetch({ subscriptions: [SUB_LINE, SUB_STOP] });
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const key = `${url.host}${url.pathname}`;
    if (down[key]) {
      return errorResponse("DEPENDENCY_UNAVAILABLE", 503, `cid-${url.host}`);
    }
    return base(input, init);
  });
  const calls = (host: string, path: string) =>
    fetchMock.mock.calls.filter(([input]) => {
      const url = new URL(String(input));
      return url.host === host && url.pathname === path;
    }).length;
  return Object.assign(fetchMock, { calls, store: base.store });
}

const block = (name: string) => screen.getByRole("region", { name });

describe("Home page", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_inf_07_home_shows_quick_actions_and_disruptions", async () => {
    const fetchMock = homeFetch();
    renderAt("/", fetchMock);

    expect(screen.getByRole("heading", { level: 2, name: "Welcome to MetroIsJustABus" })).toBeInTheDocument();
    const actions = screen.getByRole("navigation", { name: "Quick actions" });
    expect(
      within(actions)
        .getAllByRole("link")
        .map((link) => [link.textContent, link.getAttribute("href")])
    ).toEqual([
      ["Find a line or stop", "/lines"],
      ["See disruptions", "/disruptions"],
      ["Buy a ticket", "/tickets"],
    ]);

    // The disruptions in effect, highlighted as on the Disruptions screen; the planned one is left for that screen.
    const disruptions = block("Disruptions in effect");
    await waitFor(() => expect(within(disruptions).getAllByTestId("disruption-summary")).toHaveLength(1));
    const [first] = within(disruptions).getAllByTestId("disruption-summary");
    expect(first).toHaveClass("disruption-card--active");
    expect(first).toHaveTextContent(DISRUPTIONS[1].description);
    expect(disruptions).not.toHaveTextContent(DISRUPTIONS[0].description);
    // Three or fewer do not scroll, so the list is no Tab stop.
    expect(within(disruptions).getByRole("list")).not.toHaveAttribute("tabindex");
    expect(within(disruptions).getByRole("link", { name: "All disruptions" })).toHaveAttribute("href", "/disruptions");

    // A visitor gets no passenger blocks, and nothing passenger-specific is read.
    expect(screen.queryByRole("region", { name: "My tickets" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lines you follow" })).not.toBeInTheDocument();
    expect(fetchMock.calls("ticketing", "/api/v1/tickets")).toBe(0);

    fireEvent.click(within(actions).getByRole("link", { name: "See disruptions" }));
    expect(screen.getByRole("heading", { level: 2, name: "Disruptions" })).toBeInTheDocument();
  });

  it("test_fr_tkt_06_home_shows_passenger_tickets_and_lines", async () => {
    renderAt("/", homeFetch(), passenger);

    // Only tickets with journeys left whose window has not ended: the single journey ended on 5 December.
    const tickets = block("My tickets");
    await waitFor(() => expect(within(tickets).getAllByTestId("home-ticket")).toHaveLength(1));
    const [ticket] = within(tickets).getAllByTestId("home-ticket");
    await waitFor(() => expect(ticket).toHaveTextContent("Day pass"));
    expect(ticket).toHaveTextContent("Journeys left: 7");
    expect(ticket).toHaveTextContent("Valid until: 8 Dec 2026, 08:00");
    expect(within(tickets).getByRole("link", { name: "All my tickets" })).toHaveAttribute("href", "/tickets/mine");

    // Active followed lines only, named from core; the paused stop subscription is not a line.
    const lines = block("Lines you follow");
    await waitFor(() =>
      expect(within(lines).getByRole("link", { name: "3 Praça do Comércio - Alcântara" })).toHaveAttribute(
        "href",
        `/lines/${LINE_3}`
      )
    );
    expect(within(lines).getAllByTestId("home-line")).toHaveLength(1);
    expect(within(lines).getByRole("link", { name: "Manage subscriptions" })).toHaveAttribute("href", "/subscriptions");
  });

  it("test_nfr_avl_03_home_blocks_fail_on_their_own", async () => {
    renderAt("/", homeFetch({ "ticketing/api/v1/tickets": true }), passenger);

    const tickets = block("My tickets");
    const alert = await within(tickets).findByRole("alert");
    expect(alert).toHaveTextContent("cid-ticketing");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    // The other blocks and the quick actions keep working.
    await waitFor(() =>
      expect(within(block("Disruptions in effect")).getAllByTestId("disruption-summary")).toHaveLength(1)
    );
    await waitFor(() => expect(within(block("Lines you follow")).getAllByTestId("home-line")).toHaveLength(1));
    expect(within(block("Disruptions in effect")).queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Quick actions" })).toBeInTheDocument();
  });

  it("test_nfr_avl_03_home_core_and_notification_down", async () => {
    renderAt(
      "/",
      homeFetch({ "core/api/v1/disruptions": true, "notification/api/v1/subscriptions": true }),
      passenger
    );

    expect(await within(block("Disruptions in effect")).findByRole("alert")).toHaveTextContent("cid-core");
    expect(await within(block("Lines you follow")).findByRole("alert")).toHaveTextContent("cid-notification");
    await waitFor(() => expect(within(block("My tickets")).getAllByTestId("home-ticket")).toHaveLength(1));
  });

  it("test_fr_acc_02_staff_home_reads_no_passenger_data", async () => {
    const fetchMock = homeFetch();
    renderAt("/", fetchMock, tokenFor(STAFF_ID, "staff"));

    await waitFor(() =>
      expect(within(block("Disruptions in effect")).getAllByTestId("disruption-summary")).toHaveLength(1)
    );
    expect(screen.queryByRole("region", { name: "My tickets" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lines you follow" })).not.toBeInTheDocument();
    expect(fetchMock.calls("ticketing", "/api/v1/tickets")).toBe(0);
    expect(fetchMock.calls("notification", "/api/v1/subscriptions")).toBe(0);
  });

  it("test_fr_tkt_06_home_ticket_and_disruption_selection", () => {
    // Validity ends exclusive: a ticket is not usable at its valid_until.
    const endsAt = Date.parse(TICKETS[1].valid_until) / 1000;
    expect(usableTickets(TICKETS, endsAt - 1).map((t) => t.ticket_id)).toEqual([NEW_TICKET]);
    expect(usableTickets(TICKETS, endsAt)).toEqual([]);
    // Every active one, by start; planned, resolved and withdrawn ones are not in effect.
    const make = (n: number, status: "active" | "planned" | "resolved" | "withdrawn", starts_at: string) => ({
      ...DISRUPTIONS[0],
      disruption_id: `d${n}`,
      status,
      starts_at,
    });
    const picked = disruptionsInEffect([
      make(1, "planned", "2026-12-08T06:00:00Z"),
      make(2, "resolved", "2026-12-01T06:00:00Z"),
      make(3, "active", "2026-12-07T09:00:00Z"),
      make(4, "planned", "2026-12-07T06:00:00Z"),
      make(5, "active", "2026-12-07T08:00:00Z"),
      make(6, "withdrawn", "2026-12-07T08:00:00Z"),
      make(7, "active", "2026-12-06T08:00:00Z"),
      make(8, "active", "2026-12-07T10:00:00Z"),
    ]);
    expect(picked.map((d) => d.disruption_id)).toEqual(["d7", "d5", "d3", "d8"]);
  });

  it("test_fr_inf_07_home_lists_every_disruption_in_effect_in_a_scrolling_list", async () => {
    // Five in effect: all of them are in the list, which scrolls past the third and is a named Tab stop.
    const active = Array.from({ length: 5 }, (_, n) => ({
      ...DISRUPTIONS[1],
      disruption_id: `active-${n}`,
      description: `Disruption number ${n + 1}`,
      starts_at: `2026-12-07T0${n + 1}:00:00Z`,
    }));
    const base = homeFetch();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input));
      if (url.host === "core" && url.pathname === "/api/v1/disruptions") {
        return new Response(JSON.stringify({ items: [...active, DISRUPTIONS[0]] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return base(input, init);
    });
    renderAt("/", Object.assign(fetchMock, { store: base.store }));

    const disruptions = block("Disruptions in effect");
    await waitFor(() => expect(within(disruptions).getAllByTestId("disruption-summary")).toHaveLength(5));
    const list = within(disruptions).getByRole("list", {
      name: "Disruptions in effect, 5 in all: scroll for more",
    });
    expect(list).toHaveAttribute("tabindex", "0");
    expect(list).toHaveClass("home-disruptions--scroll");
    expect(within(list).getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      active.map((d) => expect.stringContaining(d.description))
    );
  });
});
