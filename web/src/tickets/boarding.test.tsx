import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { Trip } from "../api/coreNetwork";
import { createServiceClients } from "../api/services";
import type { Ticket } from "../api/ticketing";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import {
  ALCANTARA,
  COMERCIO,
  errorResponse,
  json,
  LINE_3,
  LINE_7,
  NOW,
  SANTOS,
  SODRE,
} from "../test/networkFixtures";
import {
  NEW_TICKET,
  PASSENGER_ID,
  RETIRED_TICKET,
  STAFF_ID,
  TICKETS,
  ticketingCalls,
  ticketingFetch,
  tokenFor,
} from "../test/ticketFixtures";
import { boardingServiceDays, boardingStops, nextStop, pendingBoardingKey, runningTrips } from "./boarding";
import { switchToPortuguese } from "../test/appMenu";

// Boarding with a ticket at the simulated validator (#152). NOW is 2026-12-07T10:00:00Z, 10:00 in Lisbon.

const RUNNING = "aaaa0001-0000-4000-8000-000000000001";
const DIVERTED = "aaaa0002-0000-4000-8000-000000000002";
const FINISHED = "aaaa0003-0000-4000-8000-000000000003";
const LATER = "aaaa0004-0000-4000-8000-000000000004";
const CANCELLED_NOW = "aaaa0005-0000-4000-8000-000000000005";

const at = (hhmm: string, day = "2026-12-07") => `${day}T${hhmm}:00Z`;
const stop = (sequence: number, stop_id: string, hhmm: string, expected = hhmm, alternative: string | null = null) => ({
  sequence,
  stop_id,
  local_time: hhmm,
  scheduled_at: at(hhmm),
  expected_at: at(expected),
  not_served: alternative !== null,
  alternative_stop_id: alternative,
});
const trip = (trip_id: string, stops: Trip["stops"], status: Trip["status"] = "scheduled"): Trip => ({
  trip_id,
  line_id: LINE_7,
  schedule_id: "bbbb0000-0000-4000-8000-000000000000",
  service_day: "2026-12-07",
  status,
  capacity: 40,
  updated_at: "2026-12-07T06:00:00Z",
  stops,
});

/** Line 7 at 10:00: two trips running (one diverted), one finished, one later and one cancelled. */
const LINE_7_TRIPS: Trip[] = [
  trip(LATER, [stop(1, COMERCIO, "11:00"), stop(2, SODRE, "11:10"), stop(3, SANTOS, "11:20")]),
  trip(RUNNING, [stop(1, COMERCIO, "09:50"), stop(2, SODRE, "10:00", "10:05"), stop(3, SANTOS, "10:10", "10:15")]),
  trip(DIVERTED, [stop(1, COMERCIO, "09:55"), stop(2, SODRE, "10:02", "10:02", ALCANTARA), stop(3, SANTOS, "10:12")]),
  trip(FINISHED, [stop(1, COMERCIO, "08:00"), stop(2, SODRE, "08:10"), stop(3, SANTOS, "08:20")]),
  trip(CANCELLED_NOW, [stop(1, COMERCIO, "09:50"), stop(2, SANTOS, "10:10")], "cancelled"),
];

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const PASSENGER = tokenFor(PASSENGER_ID);

type Answer = () => Response | Promise<Response>;

/**
 * Ticketing and core doubles for boarding: line 7's trips, and the validation answered from `answers`, one per
 * call. An accepted boarding uses one journey of the ticket, as Ticketing would.
 */
function boardingFetch(...answers: Answer[]) {
  let tickets: Ticket[] = TICKETS.map((ticket) => ({ ...ticket }));
  let call = 0;
  const base = ticketingFetch((url, init) => {
    if (url.pathname === "/api/v1/tickets") return json(tickets);
    return undefined;
  });
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    if (url.host === "core" && url.pathname === "/api/v1/trips" && url.searchParams.get("line_id") === LINE_7) {
      return json({ items: LINE_7_TRIPS, next_cursor: null });
    }
    if (url.host === "ticketing" && url.pathname === "/api/v1/validations" && init?.method === "POST") {
      const response = await answers[call++]();
      const body = response.status === 200 ? await response.clone().json() : null;
      if (body?.decision === "accepted") {
        tickets = tickets.map((ticket) =>
          ticket.ticket_id === body.ticket_id
            ? { ...ticket, remaining_journeys: ticket.remaining_journeys - 1 }
            : ticket
        );
      }
      return response;
    }
    return base(input, init);
  });
}

type BoardingFetch = ReturnType<typeof boardingFetch>;

const decision = (decision: "accepted" | "rejected", reason_code?: string) => () => json({
  validation_id: "cccc0000-0000-4000-8000-000000000000",
  ticket_id: NEW_TICKET,
  trip_id: RUNNING,
  stop_id: SODRE,
  validated_at: "2026-12-07T10:00:01Z",
  decision,
  ...(reason_code ? { reason_code } : {}),
});

function renderTickets(fetchMock: BoardingFetch, token: string | null = PASSENGER, clock = () => NOW) {
  if (token) {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
  }
  // Boarding is on the My tickets tab (redesign-web-shell TD-010).
  window.history.pushState({}, "", "/tickets/mine");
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

const validations = (fetchMock: BoardingFetch) =>
  ticketingCalls(fetchMock as never, "/api/v1/validations").filter((c) => c.method === "POST");
const ticket = (name: string) =>
  screen.getAllByTestId("ticket").find((item) => within(item).queryByRole("heading", { name }))!;
const type = (label: HTMLElement, value: string) => fireEvent.change(label, { target: { value } });
const choose = async (select: HTMLElement, value: string) => {
  await waitFor(() => expect(select.querySelector(`option[value="${value}"]`)).not.toBeNull());
  type(select, value);
};

/** Opens Board on the day pass and picks line 7, a trip and, if given, a stop. */
async function prepare(tripId = RUNNING, stopId?: string) {
  fireEvent.click(await screen.findByRole("button", { name: "Board Day pass" }));
  const panel = screen.getByRole("group", { name: "Board with Day pass" });
  await choose(within(panel).getByLabelText("Line"), LINE_7);
  await choose(await within(panel).findByLabelText("Trip running now"), tripId);
  if (stopId) {
    await choose(within(panel).getByLabelText("Boarding stop"), stopId);
  }
  return panel;
}

describe("Boarding with a ticket", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_val_01_passenger_boards_running_trip", async () => {
    const fetchMock = renderTickets(boardingFetch(decision("accepted")));
    await waitFor(() => expect(within(ticket("Day pass")).getByText("7")).toBeInTheDocument());
    const panel = await prepare();
    expect(panel).toHaveTextContent("validator at the bus door");

    // Only the trips running at 10:00, by departure; finished, later and cancelled trips are not offered.
    const trips = within(within(panel).getByLabelText("Trip running now")).getAllByRole("option");
    expect(trips.map((o) => o.textContent)).toEqual([
      "Choose a trip",
      "09:50 Praça do Comércio → Santos",
      "09:55 Praça do Comércio → Santos",
    ]);
    // The terminal is arrival only; the next stop, Cais do Sodré at 10:05, is chosen for the passenger.
    const stops = within(panel).getByLabelText("Boarding stop");
    expect(within(stops).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Praça do Comércio",
      "Cais do Sodré",
    ]);
    expect(stops).toHaveValue(SODRE);

    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    expect(await screen.findByText("Boarding accepted. One journey was used. Have a good trip.")).toBeInTheDocument();
    const [sent] = validations(fetchMock);
    expect(sent.body).toEqual({
      ticket_id: NEW_TICKET,
      trip_id: RUNNING,
      stop_id: SODRE,
      validated_at: "2026-12-07T10:00:00Z",
    });
    expect(sent.headers["Idempotency-Key"]).toMatch(UUID);
    expect(sent.headers.Authorization).toBe(`Bearer ${PASSENGER}`);
    // FR-VAL-05: the ticket is read again and shows the journey used.
    await waitFor(() => expect(within(ticket("Day pass")).getByText("6")).toBeInTheDocument());
    expect(window.sessionStorage.getItem(pendingBoardingKey(PASSENGER_ID))).toBeNull();

    // A second boarding is a new attempt with a new key.
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText(/Boarding accepted/)).not.toBeInTheDocument();
  });

  it("test_fr_val_05_diversion_offers_the_alternative_stop", async () => {
    const fetchMock = renderTickets(boardingFetch(decision("accepted")));
    const panel = await prepare(DIVERTED);
    const stops = within(panel).getByLabelText("Boarding stop");
    expect(within(stops).getAllByRole("option").map((o) => o.textContent)).toEqual(["Praça do Comércio", "Alcântara"]);
    expect(stops).toHaveValue(ALCANTARA);
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    await screen.findByText(/Boarding accepted/);
    expect(validations(fetchMock)[0].body).toMatchObject({ trip_id: DIVERTED, stop_id: ALCANTARA });
  });

  it("test_fr_val_03_each_rejection_reason_translated", async () => {
    const reasons: Array<[string, string]> = [
      ["TICKET_NOT_YET_VALID", "Boarding refused: this ticket is not valid yet. No journey was used."],
      ["TICKET_EXPIRED", "Boarding refused: this ticket has expired. No journey was used."],
      ["TICKET_EXHAUSTED", "Boarding refused: this ticket has no journeys left. No journey was used."],
      ["TRIP_CANCELLED", "Boarding refused: this trip is cancelled. No journey was used."],
      ["TRIP_WITHDRAWN", "Boarding refused: this trip no longer runs. No journey was used."],
      ["TRIP_OUTSIDE_BOARDING_WINDOW", "Boarding refused: this trip is not running at the moment. No journey was used."],
      ["TICKET_SUSPENDED", "Boarding refused (TICKET_SUSPENDED). No journey was used."],
      // A code that is also an Object.prototype member is still an unknown code.
      ["constructor", "Boarding refused (constructor). No journey was used."],
    ];
    for (const [code, text] of reasons) {
      cleanup();
      window.sessionStorage.clear();
      renderTickets(boardingFetch(decision("rejected", code)));
      const panel = await prepare();
      fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
      expect(await screen.findByText(text)).toBeInTheDocument();
      // Nothing is consumed: the ticket keeps its 7 journeys.
      await waitFor(() => expect(within(ticket("Day pass")).getByText("7")).toBeInTheDocument());
    }
  });

  it("test_fr_val_06_unconfirmed_boarding_retried_with_same_key", async () => {
    let now = NOW;
    const fetchMock = renderTickets(
      boardingFetch(
        () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-validate"),
        () => Promise.reject(new TypeError("Failed to fetch")),
        decision("accepted")
      ),
      PASSENGER,
      () => now
    );
    const panel = await prepare();
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));

    const alert = await screen.findByText(/may or may not have been recorded.*cid-validate/);
    expect(alert).toBeInTheDocument();
    // While unconfirmed, no other boarding can start.
    expect(screen.getByRole("button", { name: "Board Single journey" })).toBeDisabled();

    // A later retry, even after the clock moved and a network failure, resends the same body and key.
    now += 30;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(validations(fetchMock)).toHaveLength(2));
    expect(await screen.findByText(/may or may not have been recorded/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Boarding accepted/)).toBeInTheDocument();

    const sent = validations(fetchMock);
    expect(sent).toHaveLength(3);
    expect(new Set(sent.map((c) => c.headers["Idempotency-Key"])).size).toBe(1);
    expect(sent.map((c) => c.body)).toEqual([sent[0].body, sent[0].body, sent[0].body]);
    expect(sent[0].body).toMatchObject({ validated_at: "2026-12-07T10:00:00Z" });
    // One journey used in all.
    await waitFor(() => expect(within(ticket("Day pass")).getByText("6")).toBeInTheDocument());
  });

  it("test_fr_val_06_unconfirmed_boarding_survives_reload", async () => {
    // Any 503 is unconfirmed, whatever its code: the contract gives a failed trip backfill a 503 with no fixed code.
    const first = renderTickets(boardingFetch(() => errorResponse("TRIP_BACKFILL_FAILED", 503)));
    const panel = await prepare();
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    await screen.findByText(/may or may not have been recorded/);
    const [lost] = validations(first);

    // The page is reloaded: the same boarding is offered again, and its retry uses the saved key.
    cleanup();
    const second = renderTickets(boardingFetch(decision("accepted")));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Boarding accepted/)).toBeInTheDocument();
    const [retry] = validations(second);
    expect(retry.headers["Idempotency-Key"]).toBe(lost.headers["Idempotency-Key"]);
    expect(retry.body).toEqual(lost.body);
  });

  it("test_fr_val_06_double_click_sends_once", async () => {
    let release: () => void = () => undefined;
    const slow = () => new Promise<Response>((resolve) => (release = () => resolve(decision("accepted")())));
    const fetchMock = renderTickets(boardingFetch(slow, decision("accepted")));
    const panel = await prepare();
    const validate = within(panel).getByRole("button", { name: "Validate" });
    fireEvent.click(validate);
    fireEvent.click(validate);
    expect(await screen.findByText("Validating your ticket...")).toBeInTheDocument();
    release();
    expect(await screen.findByText(/Boarding accepted/)).toBeInTheDocument();
    expect(validations(fetchMock)).toHaveLength(1);
  });

  it("test_fr_val_01_stop_outside_trip_and_not_found_shown", async () => {
    renderTickets(
      boardingFetch(
        () => errorResponse("STOP_OUTSIDE_TRIP", 422),
        () => errorResponse("NOT_FOUND", 404)
      )
    );
    let panel = await prepare();
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    expect(
      await screen.findByText(/This trip does not pick up passengers at that stop\. Choose another stop\./)
    ).toBeInTheDocument();
    expect(window.sessionStorage.getItem(pendingBoardingKey(PASSENGER_ID))).toBeNull();

    // Choosing again opens the form for a new attempt.
    fireEvent.click(screen.getByRole("button", { name: "Choose again" }));
    panel = screen.getByRole("group", { name: "Board with Day pass" });
    await choose(within(panel).getByLabelText("Line"), LINE_7);
    await choose(await within(panel).findByLabelText("Trip running now"), RUNNING);
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    expect(await screen.findByText(/This ticket or trip no longer exists\./)).toBeInTheDocument();
  });

  it("test_fr_val_01_no_running_trip_message", async () => {
    const fetchMock = renderTickets(boardingFetch());
    fireEvent.click(await screen.findByRole("button", { name: "Board Day pass" }));
    const panel = screen.getByRole("group", { name: "Board with Day pass" });
    await choose(within(panel).getByLabelText("Line"), LINE_3);
    expect(await within(panel).findByText(/^No trip of this line is running now\./)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Validate" })).toBeDisabled();

    // Check again reads the line's trips once more, keeping the message in place meanwhile.
    const tripReads = () =>
      fetchMock.mock.calls.filter(([input]) => new URL(String(input)).pathname === "/api/v1/trips").length;
    const before = tripReads();
    fireEvent.click(within(panel).getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(tripReads()).toBe(before + 1));
    expect(within(panel).getByText(/^No trip of this line is running now\./)).toBeInTheDocument();
  });

  it("test_nfr_dat_03_boarding_reads_yesterday_and_today", async () => {
    const fetchMock = renderTickets(boardingFetch());
    await prepare();
    const read = fetchMock.mock.calls
      .map(([input]) => new URL(String(input)))
      .find((url) => url.host === "core" && url.pathname === "/api/v1/trips")!;
    expect(read.searchParams.get("service_day_from")).toBe("2026-12-06");
    expect(read.searchParams.get("service_day_to")).toBe("2026-12-07");

    // A trip of yesterday's service day still running after midnight is offered at 00:05.
    const late = {
      ...trip(LATER, [
        { ...stop(1, COMERCIO, "23:50"), expected_at: at("23:50", "2026-12-06") },
        { ...stop(2, SODRE, "24:10"), expected_at: at("00:10") },
        { ...stop(3, SANTOS, "24:20"), expected_at: at("00:20") },
      ]),
      service_day: "2026-12-06",
    };
    expect(runningTrips([late], Date.parse(at("00:05")))).toEqual([late]);
    expect(runningTrips([late], Date.parse(at("00:20")))).toEqual([]);
    expect(nextStop(boardingStops(late), Date.parse(at("00:05")))).toBe(SODRE);

    // Clock changes: Lisbon moves to UTC+1 at 01:00 UTC on 2027-03-28 and back to UTC+0 at 01:00 UTC on 2026-10-25.
    // Cases: 00:30 Lisbon on each change day, 00:30 the day after the spring one, 23:30 at the end of the 25-hour day.
    expect(boardingServiceDays(Date.parse("2027-03-28T00:30:00Z"))).toEqual({ from: "2027-03-27", to: "2027-03-28" });
    expect(boardingServiceDays(Date.parse("2027-03-28T23:30:00Z"))).toEqual({ from: "2027-03-28", to: "2027-03-29" });
    expect(boardingServiceDays(Date.parse("2026-10-25T23:30:00Z"))).toEqual({ from: "2026-10-24", to: "2026-10-25" });
    expect(boardingServiceDays(Date.parse("2026-10-24T23:30:00Z"))).toEqual({ from: "2026-10-24", to: "2026-10-25" });
    // A trip across the spring change: 00:50 WET, then 02:10 and 02:20 WEST. Its window is read from instants,
    // so at 02:05 WEST (01:05 UTC) it is running and the next stop is the second.
    const spring = {
      ...trip(LATER, [
        { ...stop(1, COMERCIO, "00:50"), expected_at: "2027-03-28T00:50:00Z" },
        { ...stop(2, SODRE, "02:10"), expected_at: "2027-03-28T01:10:00Z" },
        { ...stop(3, SANTOS, "02:20"), expected_at: "2027-03-28T01:20:00Z" },
      ]),
      service_day: "2027-03-28",
    };
    expect(runningTrips([spring], Date.parse("2027-03-28T01:05:00Z"))).toEqual([spring]);
    expect(runningTrips([spring], Date.parse("2027-03-28T01:20:00Z"))).toEqual([]);
    expect(nextStop(boardingStops(spring), Date.parse("2027-03-28T01:05:00Z"))).toBe(SODRE);
  });

  it("test_nfr_sec_01_board_only_on_usable_passenger_tickets", async () => {
    renderTickets(boardingFetch());
    await waitFor(() => expect(screen.getAllByTestId("ticket")).toHaveLength(3));
    // Issued with journeys left: Board shown, even past its validity, since Ticketing decides the window.
    expect(within(ticket("Day pass")).getByRole("button", { name: "Board Day pass" })).toBeInTheDocument();
    expect(within(ticket("Single journey")).getByRole("button", { name: "Board Single journey" })).toBeInTheDocument();
    // An exhausted ticket cannot board.
    const exhausted = screen.getAllByTestId("ticket").find((item) => item.textContent?.includes(RETIRED_TICKET))!;
    expect(within(exhausted).queryByRole("button", { name: /^Board/ })).not.toBeInTheDocument();

    // Visitors and staff have no tickets to board with.
    for (const token of [null, tokenFor(STAFF_ID, "staff")]) {
      cleanup();
      window.sessionStorage.clear();
      renderTickets(boardingFetch(), token);
      await screen.findByRole("heading", { level: 2, name: "My tickets" });
      expect(screen.queryByRole("button", { name: /^Board/ })).not.toBeInTheDocument();
    }
  });

  it("test_nfr_sec_01_boarding_401_expires_session_and_keeps_intent", async () => {
    renderTickets(boardingFetch(() => errorResponse("AUTHENTICATION_REQUIRED", 401)));
    const panel = await prepare();
    fireEvent.click(within(panel).getByRole("button", { name: "Validate" }));
    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    // Kept for the same account, to retry with the same key after signing in again.
    const saved = JSON.parse(window.sessionStorage.getItem(pendingBoardingKey(PASSENGER_ID))!);
    expect(saved.input).toMatchObject({ ticket_id: NEW_TICKET, trip_id: RUNNING, stop_id: SODRE });
  });

  it("test_nfr_usa_04_boarding_in_portuguese", async () => {
    renderTickets(boardingFetch(decision("rejected", "TRIP_CANCELLED")));
    const panel = await prepare();
    switchToPortuguese();
    fireEvent.click(within(panel).getByRole("button", { name: "Validar" }));
    expect(
      await screen.findByText("Entrada recusada: esta viagem foi cancelada. Não foi usada nenhuma viagem.")
    ).toBeInTheDocument();
  });
});
