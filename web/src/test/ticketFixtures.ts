import { vi } from "vitest";
import type { Occupancy, Ticket, TicketType } from "../api/ticketing";
import { errorResponse, json, networkFetch, NOW } from "./networkFixtures";

// Fixtures follow the examples in contracts/openapi/ticketing-v1.yaml.

export const PASSENGER_ID = "3f2b8c1e-6d4a-4f7b-9e21-8a5c0d7e9b14";
export const OTHER_PASSENGER_ID = "b7e4a9d2-1c3f-4e8a-a6b5-0f9d2c7e1a38";
export const STAFF_ID = "c0a1b2c3-d4e5-4f60-8a7b-9c0d1e2f3a4b";

export const SINGLE = "95b07318-6370-46eb-a53b-e8bd957c5295";
export const DAY_PASS = "1d6f0c3a-8b2e-4a7d-9f15-3c4e5a6b7d80";
export const RETIRED_TYPE = "6a7b8c9d-0e1f-4a2b-8c3d-4e5f6a7b8c9d";

export const TICKET_TYPES: TicketType[] = [
  {
    ticket_type_id: SINGLE,
    revision: 1,
    name: "Single journey",
    price: { amount: 160, currency: "EUR" },
    validity_minutes: 60,
    permitted_journeys: 1,
    conditions: "Valid on all lines",
    active: true,
  },
  {
    ticket_type_id: DAY_PASS,
    revision: 2,
    name: "Day pass",
    price: { amount: 650, currency: "EUR" },
    validity_minutes: 1440,
    permitted_journeys: 10,
    conditions: "Valid for 24 hours from purchase",
    active: true,
  },
];

export const OLD_TICKET = "0e1d2c3b-4a59-4687-9a6b-5c4d3e2f1a0b";
export const NEW_TICKET = "7f6e5d4c-3b2a-4190-8f7e-6d5c4b3a2918";
export const RETIRED_TICKET = "2a3b4c5d-6e7f-4801-9a2b-3c4d5e6f7a8b";

export const TICKETS: Ticket[] = [
  {
    ticket_id: OLD_TICKET,
    ticket_type_id: SINGLE,
    revision: 1,
    state: "issued",
    remaining_journeys: 1,
    valid_from: "2026-12-05T13:00:00Z",
    valid_until: "2026-12-05T14:00:00Z",
  },
  {
    ticket_id: NEW_TICKET,
    ticket_type_id: DAY_PASS,
    revision: 2,
    state: "issued",
    remaining_journeys: 7,
    valid_from: "2026-12-07T08:00:00Z",
    valid_until: "2026-12-08T08:00:00Z",
  },
  {
    ticket_id: RETIRED_TICKET,
    ticket_type_id: RETIRED_TYPE,
    revision: 3,
    state: "exhausted",
    remaining_journeys: 0,
    valid_from: "2026-11-01T09:00:00Z",
    valid_until: "2026-11-01T10:00:00Z",
  },
];

export const PURCHASE = {
  purchase_id: "e3d2c1b0-a9f8-4e7d-8c6b-5a4f3e2d1c0b",
  ticket_id: "f1e2d3c4-b5a6-4978-8695-a4b3c2d1e0f9",
};

export const occupancyOf = (trip_id: string, occupancy: number, capacity = 40): Occupancy => ({
  trip_id,
  observed_at: "2026-12-07T10:02:00Z",
  capacity,
  occupancy,
  available_capacity: capacity - occupancy,
});

function base64Url(value: unknown): string {
  return btoa(JSON.stringify(value)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** An unsigned token the web app can decode; Ticketing verifies the real one (Invariant 2). */
export function tokenFor(sub: string, role: "passenger" | "staff" = "passenger"): string {
  return `${base64Url({ alg: "RS256", typ: "JWT" })}.${base64Url({ sub, role, exp: NOW + 3600 })}.sig`;
}

export type TicketingHandler = (url: URL, init?: RequestInit) => Response | undefined;

/**
 * A fetch double for Ticketing's passenger operations, falling back to the core fixtures for every
 * other host. `override` runs first, so a test can make one operation fail or answer differently.
 */
export function ticketingFetch(override?: TicketingHandler) {
  const core = networkFetch();
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    if (url.host !== "ticketing") {
      return core(input, init);
    }
    const custom = override?.(url, init);
    if (custom) {
      return custom;
    }
    const path = url.pathname;
    if (path === "/health") return json({ status: "ready", component: "ticketing" });
    if (path === "/api/v1/ticket-types") return json(TICKET_TYPES);
    if (path === "/api/v1/tickets") return json(TICKETS);
    if (path === "/api/v1/purchases" && init?.method === "POST") return json(PURCHASE, 201);
    return errorResponse("NOT_FOUND", 404);
  });
}

export type TicketingFetch = ReturnType<typeof ticketingFetch>;

/** Ticketing calls made so far, with their method, headers and body. */
export function ticketingCalls(fetchMock: TicketingFetch, pathname?: string) {
  return fetchMock.mock.calls
    .map(([input, init]) => ({
      url: new URL(String(input)),
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    }))
    .filter(({ url }) => url.host === "ticketing" && url.pathname.startsWith("/api/v1/"))
    .filter(({ url }) => !pathname || url.pathname === pathname);
}
