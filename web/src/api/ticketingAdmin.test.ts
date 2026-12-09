import { describe, expect, it, vi } from "vitest";
import { ApiError, BackendClient } from "./client";
import { isNotServedYet, TicketingAdminClient } from "./ticketingAdmin";

const TYPE_ID = "95b07318-6370-46eb-a53b-e8bd957c5295";
const TICKET_ID = "4d97de21-d5eb-421a-a9a7-6efdb7fb1b01";
const TRIP_ID = "5703a225-fc60-4845-a289-0cd028558b74";
const LINE_ID = "a5b13220-b950-4065-9009-2f59b6881e59";

describe("TicketingAdminClient", () => {
  it("test_fr_tkt_10_ticketing_admin_client_sends_staff_token_and_filters", async () => {
    const fetchMock = vi.fn(
      async (_url: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify([]), { status: 200 })
    );
    const admin = new TicketingAdminClient(
      new BackendClient({ baseUrl: "http://ticketing", fetchImpl: fetchMock as unknown as typeof fetch })
    );
    const terms = {
      name: "Single journey",
      price: { amount: 160, currency: "EUR" },
      validity_minutes: 60,
      permitted_journeys: 1,
      conditions: "Valid on all lines",
      active: true,
    };

    await admin.listTicketTypes("jwt-staff");
    await admin.createTicketType("jwt-staff", terms, "key-1");
    await admin.replaceTicketType("jwt-staff", TYPE_ID, { ...terms, active: false });
    await admin.listTickets(
      "jwt-staff",
      { ticketTypeId: TYPE_ID, state: "issued", from: "2026-12-01T00:00:00Z", until: "2026-12-08T00:00:00Z" },
      "c-2"
    );
    await admin.getTicket("jwt-staff", TICKET_ID);
    await admin.listValidations("jwt-staff", { lineId: LINE_ID, from: "2026-12-07T00:00:00Z", limit: 1 });
    await admin.listOccupancyHistory("jwt-staff", TRIP_ID);
    await admin.getOccupancy(TRIP_ID);
    await admin.listPublicTicketTypes();

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      request: `${init?.method} ${String(url)}`,
      headers: init?.headers as Record<string, string>,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    }));
    expect(calls.map((c) => c.request)).toEqual([
      "GET http://ticketing/api/v1/admin/ticket-types",
      "POST http://ticketing/api/v1/admin/ticket-types",
      `PUT http://ticketing/api/v1/admin/ticket-types/${TYPE_ID}`,
      `GET http://ticketing/api/v1/admin/tickets?ticket_type_id=${TYPE_ID}&state=issued&from=2026-12-01T00%3A00%3A00Z&until=2026-12-08T00%3A00%3A00Z&cursor=c-2`,
      `GET http://ticketing/api/v1/admin/tickets/${TICKET_ID}`,
      `GET http://ticketing/api/v1/admin/validations?line_id=${LINE_ID}&from=2026-12-07T00%3A00%3A00Z&limit=1`,
      `GET http://ticketing/api/v1/admin/trips/${TRIP_ID}/occupancy`,
      `GET http://ticketing/api/v1/trips/${TRIP_ID}/occupancy`,
      "GET http://ticketing/api/v1/ticket-types",
    ]);
    // Staff operations carry the token; the public reads do not.
    expect(calls.slice(0, 7).every((c) => c.headers.Authorization === "Bearer jwt-staff")).toBe(true);
    expect(calls.slice(7).every((c) => c.headers.Authorization === undefined)).toBe(true);
    expect(calls[1].headers["Idempotency-Key"]).toBe("key-1");
    expect(calls[1].body).toEqual(terms);
    expect(calls[2].body).toEqual({ ...terms, active: false });
  });

  it("test_fr_tkt_10_route_not_served_yet_is_told_apart", () => {
    // TD-003: a served route always answers with the contract's error envelope.
    expect(isNotServedYet(new ApiError("HTTP_ERROR", "", "", 404))).toBe(true);
    expect(isNotServedYet(new ApiError("HTTP_ERROR", "", "", 405))).toBe(true);
    expect(isNotServedYet(new ApiError("NOT_FOUND", "", "", 404))).toBe(false);
    expect(isNotServedYet(new ApiError("HTTP_ERROR", "", "", 500))).toBe(false);
  });
});
