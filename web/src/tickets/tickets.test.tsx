import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { clock, errorResponse, json } from "../test/networkFixtures";
import {
  DAY_PASS,
  NEW_TICKET,
  OLD_TICKET,
  OTHER_PASSENGER_ID,
  PASSENGER_ID,
  PURCHASE,
  RETIRED_TICKET,
  SINGLE,
  STAFF_ID,
  TICKETS,
  ticketingCalls,
  ticketingFetch,
  tokenFor,
  type TicketingFetch,
} from "../test/ticketFixtures";
import { pendingPurchaseKey } from "./purchase";

const PENDING = pendingPurchaseKey(PASSENGER_ID);
const OTHER_PENDING = pendingPurchaseKey(OTHER_PASSENGER_ID);

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Opens the Buy tickets tab, or the My tickets tab at "/tickets/mine" (redesign-web-shell TD-010). */
function renderTickets(fetchMock: TicketingFetch = ticketingFetch(), token?: string, path = "/tickets") {
  if (token) {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
  }
  window.history.pushState({}, "", path);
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
  return fetchMock;
}

const purchases = (fetchMock: TicketingFetch) => ticketingCalls(fetchMock, "/api/v1/purchases");

/** Opens the confirmation for a type and confirms the shown price. */
async function buy(typeName: string, amount: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Buy ${typeName}` }));
  const confirm = screen.getByRole("group", { name: `Buy ${typeName}` });
  expect(confirm).toHaveTextContent(`Amount to pay: ${amount}`);
  expect(confirm).toHaveTextContent("Payment is simulated");
  fireEvent.click(within(confirm).getByRole("button", { name: "Confirm payment" }));
}

/** Answers the purchase from a list of responses, one per call. */
function purchaseAnswers(...answers: Array<() => Response>) {
  let call = 0;
  return ticketingFetch((url, init) =>
    url.pathname === "/api/v1/purchases" && init?.method === "POST" ? answers[call++]() : undefined
  );
}

describe("Ticket screens", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_tkt_02_ticket_types_listed_without_token", async () => {
    const fetchMock = renderTickets();

    const single = (await screen.findByRole("heading", { name: "Single journey" })).closest("li")!;
    expect(single).toHaveTextContent("Price€1.60");
    expect(single).toHaveTextContent("Validity1 hour");
    expect(single).toHaveTextContent("Journeys1");
    expect(single).toHaveTextContent("ConditionsValid on all lines");
    const dayPass = screen.getByRole("heading", { name: "Day pass" }).closest("li")!;
    expect(dayPass).toHaveTextContent("Price€6.50");
    expect(dayPass).toHaveTextContent("Validity1 day");

    // A visitor sees the catalogue and a Buy on each type that leads to the sign-in, not to a purchase (TD-012).
    expect(screen.getByText(/Sign in with a passenger account to buy tickets/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Buy/ })).not.toBeInTheDocument();
    const buySingle = within(single).getByRole("link", { name: "Buy Single journey (sign in first)" });
    expect(buySingle).toHaveTextContent(/^Buy$/);
    expect(buySingle).toHaveAttribute("href", "/account");
    expect(within(dayPass).getByRole("link", { name: "Buy Day pass (sign in first)" })).toHaveAttribute(
      "href",
      "/account"
    );
    const [typesCall] = ticketingCalls(fetchMock, "/api/v1/ticket-types");
    expect(typesCall.headers.Authorization).toBeUndefined();
    expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(0);

    fireEvent.click(buySingle);
    expect(screen.getByRole("heading", { level: 2, name: "Account" })).toBeInTheDocument();
    expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(0);
  });

  it("test_fr_tkt_06_ticket_types_and_my_tickets_searched", async () => {
    renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID));
    await screen.findByRole("heading", { name: "Single journey" });
    // The types, by name or conditions, from a form that stays in view (TD-014).
    const types = screen.getByRole("searchbox", { name: "Search ticket types" });
    expect(types.closest("form")).toHaveClass("search-form--sticky");
    fireEvent.change(types, { target: { value: "DAY" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("heading", { name: "Day pass" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Single journey" })).not.toBeInTheDocument();
    cleanup();

    // The passenger's tickets, by type name or state.
    renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID), "/tickets/mine");
    await waitFor(() => expect(screen.getAllByTestId("ticket")).toHaveLength(3));
    const mine = screen.getByRole("searchbox", { name: "Search your tickets" });
    fireEvent.change(mine, { target: { value: "day pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("ticket")).toHaveLength(1);
    expect(screen.getByTestId("ticket")).toHaveTextContent("Day pass");
    fireEvent.change(mine, { target: { value: "nothing like it" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.queryAllByTestId("ticket")).toHaveLength(0);
    expect(screen.getByText("Nothing matches your search.")).toBeInTheDocument();
  });

  it("test_fr_tkt_02_ticket_types_unavailable_shows_retry", async () => {
    let down = true;
    const fetchMock = renderTickets(
      ticketingFetch((url) =>
        url.pathname === "/api/v1/ticket-types" && down
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-types")
          : undefined
      )
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Ticketing is temporarily unavailable.");
    expect(alert).toHaveTextContent("cid-types");
    // The client's one automatic retry of a read was used before the message.
    expect(ticketingCalls(fetchMock, "/api/v1/ticket-types")).toHaveLength(2);

    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: "Single journey" })).toBeInTheDocument();
  });

  it("test_fr_tkt_03_passenger_buys_after_confirming_price", async () => {
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID));

    await buy("Single journey", "€1.60");

    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    const [call] = purchases(fetchMock);
    expect(call.headers.Authorization).toBe(`Bearer ${tokenFor(PASSENGER_ID)}`);
    expect(call.headers["Idempotency-Key"]).toMatch(UUID);
    expect(call.body).toEqual({ ticket_type_id: SINGLE });
    expect(purchases(fetchMock)).toHaveLength(1);
    // The outcome is known, so no intent is kept, and the ticket list is read again.
    expect(window.sessionStorage.getItem(PENDING)).toBeNull();
    await waitFor(() => expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(2));
  });

  it("test_nfr_usa_03_purchase_confirmation_keeps_keyboard_focus", async () => {
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID));

    // Buy is replaced by the confirmation, so focus moves to Confirm payment instead of the top of the page.
    fireEvent.click(await screen.findByRole("button", { name: "Buy Single journey" }));
    const confirm = screen.getByRole("group", { name: "Buy Single journey" });
    expect(within(confirm).getByRole("button", { name: "Confirm payment" })).toHaveFocus();

    // Cancel is replaced by Buy again, which takes the focus back.
    fireEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Buy Single journey" })).toHaveFocus();
    expect(purchases(fetchMock)).toHaveLength(0);
  });

  it("test_fr_tkt_04_declined_payment_offers_new_attempt_with_new_key", async () => {
    const fetchMock = renderTickets(
      purchaseAnswers(
        () => errorResponse("PAYMENT_DECLINED", 422, "cid-declined"),
        () => json(PURCHASE, 201)
      ),
      tokenFor(PASSENGER_ID)
    );

    await buy("Day pass", "€6.50");
    const alert = await screen.findByText(/Payment declined. No ticket was issued./);
    expect(alert).toHaveTextContent("cid-declined");
    expect(window.sessionStorage.getItem(PENDING)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    const confirm = screen.getByRole("group", { name: "Buy Day pass" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Confirm payment" }));
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();

    const [first, second] = purchases(fetchMock);
    expect(second.body).toEqual({ ticket_type_id: DAY_PASS });
    expect(second.headers["Idempotency-Key"]).not.toBe(first.headers["Idempotency-Key"]);
  });

  it("test_fr_tkt_03_unavailable_type_reloads_list", async () => {
    const fetchMock = renderTickets(
      purchaseAnswers(() => errorResponse("TICKET_TYPE_UNAVAILABLE", 422)),
      tokenFor(PASSENGER_ID)
    );

    await buy("Single journey", "€1.60");

    expect(await screen.findByText(/This ticket type is no longer available./)).toBeInTheDocument();
    await waitFor(() => expect(ticketingCalls(fetchMock, "/api/v1/ticket-types")).toHaveLength(2));
    expect(window.sessionStorage.getItem(PENDING)).toBeNull();
  });

  it("test_fr_tkt_05_unconfirmed_purchase_retries_manually_with_same_key", async () => {
    const fetchMock = renderTickets(
      purchaseAnswers(
        () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-down"),
        () => json(PURCHASE, 201)
      ),
      tokenFor(PASSENGER_ID)
    );

    await buy("Single journey", "€1.60");

    const alert = await screen.findByText(/We could not confirm your purchase/);
    expect(alert).toHaveTextContent("Single journey");
    expect(alert).toHaveTextContent("cid-down");
    // No automatic retry of a purchase, and no second purchase can start meanwhile.
    expect(purchases(fetchMock)).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Buy Day pass" })).toBeDisabled();
    const saved = JSON.parse(window.sessionStorage.getItem(PENDING)!);
    expect(saved).toEqual({
      accountId: PASSENGER_ID,
      ticketTypeId: SINGLE,
      key: purchases(fetchMock)[0].headers["Idempotency-Key"],
    });

    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    const [first, retry] = purchases(fetchMock);
    expect(retry.headers["Idempotency-Key"]).toBe(first.headers["Idempotency-Key"]);
    expect(retry.body).toEqual(first.body);
    expect(window.sessionStorage.getItem(PENDING)).toBeNull();
  });

  it("test_fr_tkt_05_reconcile_purchase_and_start_a_new_intent", async () => {
    const fetchMock = renderTickets(
      purchaseAnswers(
        () => errorResponse("PURCHASE_RECONCILIATION_REQUIRED", 503),
        () => errorResponse("DEPENDENCY_UNAVAILABLE", 503),
        () => errorResponse("PURCHASE_CANCELLED", 422),
        () => json(PURCHASE, 201)
      ),
      tokenFor(PASSENGER_ID)
    );

    await buy("Single journey", "€1.60");
    expect(await screen.findByText(/This purchase needs manual review/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Buy Day pass" })).toBeDisabled();
    const saved = window.sessionStorage.getItem(PENDING);
    expect(saved).not.toBeNull();
    expect(purchases(fetchMock)).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/The ticket may already have been issued/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(PENDING)).toBe(saved);
    expect(screen.getByRole("button", { name: "Buy Day pass" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/Your purchase was cancelled/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(PENDING)).toBeNull();
    const [first, retry, cancelled] = purchases(fetchMock);
    for (const call of [retry, cancelled]) {
      expect(call.headers["Idempotency-Key"]).toBe(first.headers["Idempotency-Key"]);
      expect(call.body).toEqual(first.body);
    }

    await buy("Single journey", "€1.60");
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    expect(purchases(fetchMock)[3].headers["Idempotency-Key"]).not.toBe(first.headers["Idempotency-Key"]);
  });

  it("test_fr_tkt_05_unconfirmed_purchase_cannot_be_dismissed_or_bought_again", async () => {
    // The first request may have committed in Ticketing, so a second key could issue a second ticket.
    const fetchMock = renderTickets(
      purchaseAnswers(
        () => errorResponse("DEPENDENCY_UNAVAILABLE", 503),
        () => json(PURCHASE, 201),
        () => json(PURCHASE, 201)
      ),
      tokenFor(PASSENGER_ID)
    );

    await buy("Single journey", "€1.60");
    const alert = (await screen.findByText(/We could not confirm your purchase/)).closest("div")!;
    expect(alert).toHaveTextContent("you can buy another ticket once this purchase is confirmed or declined");
    expect(within(alert).queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Buy Single journey" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Buy Day pass" })).toBeDisabled();

    // Leaving and coming back still offers only the retry, with the same key.
    const key = purchases(fetchMock)[0].headers["Idempotency-Key"];
    cleanup();
    renderTickets(fetchMock, tokenFor(PASSENGER_ID));
    expect(await screen.findByText(/Single journey: We could not confirm your purchase/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Buy Single journey" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    expect(purchases(fetchMock)[1].headers["Idempotency-Key"]).toBe(key);

    // Once Ticketing has answered, buying the same type again is a deliberate new purchase.
    await buy("Single journey", "€1.60");
    await waitFor(() => expect(purchases(fetchMock)).toHaveLength(3));
    expect(purchases(fetchMock)[2].headers["Idempotency-Key"]).not.toBe(key);
  });

  it("test_fr_tkt_05_pending_intent_survives_another_accounts_purchase", async () => {
    const intent = { accountId: PASSENGER_ID, ticketTypeId: DAY_PASS, key: "saved-key-1" };
    window.sessionStorage.setItem(PENDING, JSON.stringify(intent));

    // Another passenger signs in on the same tab and buys a ticket.
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(OTHER_PASSENGER_ID));
    await buy("Single journey", "€1.60");
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(OTHER_PENDING)).toBeNull();
    expect(JSON.parse(window.sessionStorage.getItem(PENDING)!)).toEqual(intent);

    // The first passenger signs back in and can still retry with the original key.
    cleanup();
    renderTickets(fetchMock, tokenFor(PASSENGER_ID));
    expect(await screen.findByText(/Day pass: We could not confirm your purchase/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    expect(purchases(fetchMock)[1].headers["Idempotency-Key"]).toBe("saved-key-1");
  });

  it("test_fr_tkt_05_reload_offers_saved_intent_to_same_account_only", async () => {
    const intent = { accountId: PASSENGER_ID, ticketTypeId: DAY_PASS, key: "saved-key-1" };
    window.sessionStorage.setItem(PENDING, JSON.stringify(intent));

    const fetchMock = renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID));
    expect(await screen.findByText(/Day pass: We could not confirm your purchase/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry purchase" }));
    expect(await screen.findByText(/Ticket purchased/)).toBeInTheDocument();
    const [retry] = purchases(fetchMock);
    expect(retry.headers["Idempotency-Key"]).toBe("saved-key-1");
    expect(retry.body).toEqual({ ticket_type_id: DAY_PASS });
  });

  it("test_fr_tkt_05_saved_intent_hidden_from_another_account", async () => {
    const intent = { accountId: PASSENGER_ID, ticketTypeId: DAY_PASS, key: "saved-key-1" };
    window.sessionStorage.setItem(PENDING, JSON.stringify(intent));

    renderTickets(ticketingFetch(), tokenFor(OTHER_PASSENGER_ID));
    expect(await screen.findByRole("button", { name: "Buy Day pass" })).toBeEnabled();
    expect(screen.queryByText(/We could not confirm your purchase/)).not.toBeInTheDocument();
  });

  it("test_nfr_sec_01_staff_cannot_buy_or_list_tickets", async () => {
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(STAFF_ID, "staff"));

    expect(await screen.findByRole("heading", { name: "Single journey" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Buying tickets is only possible using a passenger account.");
    expect(screen.queryByRole("button", { name: /^Buy/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "My tickets" })).not.toBeInTheDocument();
    expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(0);
  });

  it("test_nfr_sec_01_purchase_401_expires_session_and_keeps_intent", async () => {
    renderTickets(
      purchaseAnswers(() => errorResponse("AUTHENTICATION_REQUIRED", 401)),
      tokenFor(PASSENGER_ID)
    );

    await buy("Single journey", "€1.60");

    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    expect(JSON.parse(window.sessionStorage.getItem(PENDING)!)).toMatchObject({
      accountId: PASSENGER_ID,
      ticketTypeId: SINGLE,
    });
    expect(screen.queryByText("Processing payment...")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Buy Single journey (sign in first)" })).toHaveAttribute("href", "/account");
  });

  it("test_fr_tkt_06_own_tickets_listed_with_state_journeys_validity_and_id", async () => {
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID), "/tickets/mine");

    const section = (await screen.findByRole("heading", { name: "My tickets" })).closest("section")!;
    const items = await within(section).findAllByTestId("ticket");
    // Newest validity first.
    expect(items.map((item) => within(item).getByText(/^[0-9a-f-]{36}$/).textContent)).toEqual([
      NEW_TICKET,
      OLD_TICKET,
      RETIRED_TICKET,
    ]);
    expect(items[0]).toHaveTextContent("Day pass");
    expect(items[0]).toHaveTextContent("StateIssued");
    expect(items[0]).toHaveTextContent("Journeys left7");
    expect(items[0]).toHaveTextContent("Valid from7 Dec 2026, 08:00");
    expect(items[0]).toHaveTextContent("Valid until8 Dec 2026, 08:00");
    // A type no longer sold keeps its ticket listed.
    expect(items[2]).toHaveTextContent("StateNo journeys left");
    expect(items[2]).toHaveTextContent("Ticket type no longer sold");

    const [call] = ticketingCalls(fetchMock, "/api/v1/tickets");
    expect(call.headers.Authorization).toBe(`Bearer ${tokenFor(PASSENGER_ID)}`);
  });

  it("test_fr_tkt_06_ticket_states_translated_and_unknown_state_shown", async () => {
    // The contract's three states read in words; a state added later shows its code (TD-003).
    const listed = [
      { ...TICKETS[0], state: "expired" },
      { ...TICKETS[1], state: "exhausted", remaining_journeys: 0 },
      { ...TICKETS[2], state: "suspended" },
    ];
    renderTickets(
      ticketingFetch((url) => (url.pathname === "/api/v1/tickets" ? json(listed) : undefined)),
      tokenFor(PASSENGER_ID),
      "/tickets/mine"
    );

    // Listed newest validity first: TICKETS[1], TICKETS[0], TICKETS[2].
    const items = await screen.findAllByTestId("ticket");
    expect(items.map((item) => within(item).getByText(/^State$/).nextSibling?.textContent)).toEqual([
      "No journeys left",
      "Expired",
      "suspended",
    ]);
  });

  it("test_nfr_dat_03_ticket_validity_across_dst_change", async () => {
    // 2026-10-25: Lisbon clocks go back at 02:00 WEST, so 00:30Z and 01:30Z are both 01:30.
    const ticket = {
      ...TICKETS[0],
      valid_from: "2026-10-25T00:30:00Z",
      valid_until: "2026-10-25T01:30:00Z",
    };
    renderTickets(
      ticketingFetch((url) => (url.pathname === "/api/v1/tickets" ? json([ticket]) : undefined)),
      tokenFor(PASSENGER_ID),
      "/tickets/mine"
    );

    const item = await screen.findByTestId("ticket");
    expect(item).toHaveTextContent("Valid from25 Oct 2026, 01:30");
    expect(item).toHaveTextContent("Valid until25 Oct 2026, 01:30");
  });

  it("test_fr_tkt_06_own_tickets_unavailable_keeps_types", async () => {
    let down = true;
    renderTickets(
      ticketingFetch((url) =>
        url.pathname === "/api/v1/tickets" && down
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-tickets")
          : undefined
      ),
      tokenFor(PASSENGER_ID),
      "/tickets/mine"
    );

    const section = (await screen.findByRole("heading", { name: "My tickets" })).closest("section")!;
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent("Ticketing is temporarily unavailable.");
    expect(alert).toHaveTextContent("cid-tickets");
    // The Buy tickets tab still sells.
    fireEvent.click(screen.getByRole("link", { name: "Buy tickets" }));
    expect(await screen.findByRole("button", { name: "Buy Single journey" })).toBeEnabled();

    fireEvent.click(screen.getByRole("link", { name: "My tickets" }));
    down = false;
    const mine = (await screen.findByRole("heading", { name: "My tickets" })).closest("section")!;
    fireEvent.click(within(await within(mine).findByRole("alert")).getByRole("button", { name: "Retry" }));
    expect(await within(mine).findAllByTestId("ticket")).toHaveLength(3);
  });

  it("test_nfr_sec_01_ticket_read_401_expires_session", async () => {
    renderTickets(
      ticketingFetch((url) =>
        url.pathname === "/api/v1/tickets" ? errorResponse("AUTHENTICATION_REQUIRED", 401) : undefined
      ),
      tokenFor(PASSENGER_ID),
      "/tickets/mine"
    );

    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    // The tab now asks to sign in and lists no ticket.
    expect(screen.getByRole("region", { name: "My tickets" })).toHaveTextContent(
      "Sign in with a passenger account to see your tickets."
    );
    expect(screen.queryAllByTestId("ticket")).toHaveLength(0);
  });

  it("test_fr_tkt_06_buy_and_my_tickets_tabs", async () => {
    renderTickets(ticketingFetch(), tokenFor(PASSENGER_ID));

    // Buy tickets is /tickets; My tickets is /tickets/mine, each with its own list (TD-010).
    const tabs = screen.getByRole("navigation", { name: "Buy or see tickets" });
    expect(within(tabs).getAllByRole("link").map((link) => [link.textContent, link.getAttribute("href")])).toEqual([
      ["Buy tickets", "/tickets"],
      ["My tickets", "/tickets/mine"],
    ]);
    expect(within(tabs).getByRole("link", { name: "Buy tickets" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("button", { name: "Buy Single journey" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "My tickets" })).not.toBeInTheDocument();

    fireEvent.click(within(tabs).getByRole("link", { name: "My tickets" }));
    expect(window.location.pathname).toBe("/tickets/mine");
    const mineTabs = screen.getByRole("navigation", { name: "Buy or see tickets" });
    expect(within(mineTabs).getByRole("link", { name: "My tickets" })).toHaveAttribute("aria-current", "page");
    // Only the open tab is marked, though "/tickets/mine" begins with "/tickets".
    const buyTab = within(mineTabs).getByRole("link", { name: "Buy tickets" });
    expect(buyTab).not.toHaveAttribute("aria-current");
    expect(buyTab).not.toHaveClass("nav-link--active");
    expect(await screen.findAllByTestId("ticket")).toHaveLength(3);
    expect(screen.queryByRole("heading", { name: "Ticket types" })).not.toBeInTheDocument();
    // The primary navigation keeps Tickets highlighted on the My tickets tab.
    expect(
      within(screen.getByRole("navigation", { name: "Primary navigation" })).getByRole("link", { name: "Tickets" })
    ).toHaveAttribute("aria-current", "true");
  });

  it("test_fr_tkt_06_my_tickets_tab_for_visitor_and_staff", async () => {
    const fetchMock = renderTickets(ticketingFetch(), undefined, "/tickets/mine");
    expect(screen.getByRole("heading", { level: 2, name: "My tickets" })).toBeInTheDocument();
    // "Sign in" in the sentence is the link to the sign-in, and the sentence has no other link (TD-012).
    const mine = screen.getByRole("region", { name: "My tickets" });
    const sentence = within(mine).getByText((_, element) =>
      element?.tagName === "P" && element.textContent === "Sign in with a passenger account to see your tickets."
    );
    expect(within(sentence).getAllByRole("link")).toHaveLength(1);
    expect(within(sentence).getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/account");
    expect(within(mine).queryByRole("link", { name: "Go to sign-in" })).not.toBeInTheDocument();
    // A visitor has no tickets to search.
    expect(within(mine).queryByRole("search")).not.toBeInTheDocument();
    expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(0);
  });

  it("test_nfr_sec_01_staff_my_tickets_tab_reads_nothing", async () => {
    const fetchMock = renderTickets(ticketingFetch(), tokenFor(STAFF_ID, "staff"), "/tickets/mine");
    expect(screen.getByRole("note")).toHaveTextContent("Only passenger accounts have tickets.");
    expect(screen.queryAllByTestId("ticket")).toHaveLength(0);
    expect(ticketingCalls(fetchMock, "/api/v1/tickets")).toHaveLength(0);
  });
});
