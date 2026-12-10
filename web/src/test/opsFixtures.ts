import type { AuditEntry } from "../api/coreAdmin";
import type { Disruption } from "../api/coreNetwork";
import type { Occupancy } from "../api/ticketing";
import type { StaffTicket, StaffTicketType, ValidationHistory } from "../api/ticketingAdmin";
import { DAY_TRIPS, staffFetch, type StaffHandler, TRIP_TO_COME } from "./adminFixtures";
import { DISRUPTIONS, errorResponse, json, LINE_3, SANTOS, SODRE, TRIP_DELAYED } from "./networkFixtures";
import {
  DAY_PASS,
  occupancyOf,
  OTHER_PASSENGER_ID,
  PASSENGER_ID,
  RETIRED_TYPE,
  SINGLE,
  STAFF_ID,
  TICKET_TYPES,
} from "./ticketFixtures";

// Fixtures follow disruption-v1 and the staff operations of core-v1.yaml and ticketing-v1.yaml.
// NOW is 2026-12-07T10:00:00Z (networkFixtures).

export const RESOLVED_ID = "0d7c7e57-3f4c-4e1b-8a49-6a2f4f1c2b3d";
export const NEW_DISRUPTION_ID = "8e8e8e8e-1f1f-4a2a-9b3b-4c4c4c4c4c4c";

export const [PLANNED, ACTIVE_DELAY] = DISRUPTIONS;

export const RESOLVED: Disruption = {
  disruption_id: RESOLVED_ID,
  type: "cancellation",
  status: "resolved",
  description: "Line 3 cancelled during the march.",
  starts_at: "2026-12-01T09:00:00Z",
  ends_at: "2026-12-01T12:00:00Z",
  resolved_at: "2026-12-01T11:00:00Z",
  withdrawn_at: null,
  delay_minutes: null,
  delay_from_sequence: null,
  line_ids: [LINE_3],
  stop_ids: [],
  trip_ids: [TRIP_DELAYED],
  updated_at: "2026-12-01T11:00:00Z",
};

export const ADMIN_DISRUPTIONS: Disruption[] = [PLANNED, ACTIVE_DELAY, RESOLVED];

export const UNPUBLISHED_TYPE = "4b4b4b4b-5c5c-4d6d-8e7e-9f8f9f8f9f8f";

/** The staff list: an inactive type, and a type without published terms (StaffTicketTypes). */
export const STAFF_TICKET_TYPES: StaffTicketType[] = [
  ...TICKET_TYPES.filter((type) => type.ticket_type_id !== RETIRED_TYPE),
  {
    ticket_type_id: RETIRED_TYPE,
    revision: 3,
    name: "Old weekly pass",
    price: { amount: 1200, currency: "EUR" },
    validity_minutes: 10080,
    permitted_journeys: 30,
    conditions: "Withdrawn from sale",
    active: false,
  },
  { ticket_type_id: UNPUBLISHED_TYPE, active: false, revision: null },
];

export const STAFF_TICKET: StaffTicket = {
  ticket_id: "4d97de21-d5eb-421a-a9a7-6efdb7fb1b01",
  ticket_type_id: SINGLE,
  account_id: PASSENGER_ID,
  revision: 2,
  state: "issued",
  remaining_journeys: 1,
  purchased_at: "2026-12-05T13:00:00Z",
  valid_from: "2026-12-05T13:00:00Z",
  valid_until: "2026-12-05T14:00:00Z",
};

export const OTHER_TICKET: StaffTicket = {
  ...STAFF_TICKET,
  ticket_id: "5e08ef32-e6fc-432b-b0b5-7f0e0c8d2c12",
  ticket_type_id: DAY_PASS,
  account_id: OTHER_PASSENGER_ID,
  state: "exhausted",
  remaining_journeys: 0,
};

export const HISTORY: ValidationHistory = {
  validations: [
    {
      validation_id: "a1a1a1a1-b2b2-4c3c-8d4d-e5e5e5e5e5e5",
      ticket_id: STAFF_TICKET.ticket_id,
      trip_id: TRIP_TO_COME,
      stop_id: SODRE,
      validated_at: "2026-12-07T09:30:00Z",
      decision: "accepted",
    },
    {
      validation_id: "b2b2b2b2-c3c3-4d4d-8e5e-f6f6f6f6f6f6",
      ticket_id: OTHER_TICKET.ticket_id,
      trip_id: TRIP_TO_COME,
      stop_id: SANTOS,
      validated_at: "2026-12-07T09:35:00Z",
      decision: "rejected",
      reason_code: "TICKET_EXHAUSTED",
    },
  ],
  next_cursor: null,
  accepted_count: 41,
  rejected_count: 3,
};

export const OBSERVATIONS: Occupancy[] = [
  { ...occupancyOf(TRIP_TO_COME, 0, 80), observed_at: "2026-12-07T09:00:00Z" },
  { ...occupancyOf(TRIP_TO_COME, 12, 80), observed_at: "2026-12-07T09:30:00Z" },
];

// ---- Audit trail (audit-entry-v1) ----

export const OTHER_STAFF_ID = "7d7d7d7d-8e8e-4f9f-a0a0-b1b1b1b1b1b1";
export const SCHEDULE_ID = "b9be73fe-1927-4c26-b743-56d3b00fa720";

const entry = (
  n: number,
  occurredAt: string,
  actor: string | null,
  rest: Pick<AuditEntry, "entity_type" | "entity_id" | "action" | "snapshot">
): AuditEntry => ({
  audit_entry_id: `${n}${n}${n}${n}${n}${n}${n}${n}-0000-4000-8000-00000000000${n}`,
  occurred_at: occurredAt,
  actor_account_id: actor,
  correlation_id: `corr-${n}`,
  ...rest,
});

/** First page, newest first: the signed-in staff member's disruption, then a colleague's line change. */
export const AUDIT_PAGE_1: AuditEntry[] = [
  entry(1, "2026-12-07T09:30:00Z", STAFF_ID, {
    entity_type: "disruption",
    entity_id: RESOLVED_ID,
    action: "registered",
    snapshot: { ...RESOLVED, status: "planned", resolved_at: null },
  }),
  entry(2, "2026-12-06T15:00:00Z", OTHER_STAFF_ID, {
    entity_type: "line",
    entity_id: LINE_3,
    action: "updated",
    snapshot: { line_id: LINE_3, code: "3", name: "Praça do Comércio - Alcântara", status: "active", stops: [] },
  }),
];

/** Second page: a published schedule and an anonymised stop deactivation. */
export const AUDIT_PAGE_2: AuditEntry[] = [
  entry(3, "2026-12-03T10:00:00Z", OTHER_STAFF_ID, {
    entity_type: "schedule",
    entity_id: SCHEDULE_ID,
    action: "published",
    snapshot: { schedule_id: SCHEDULE_ID, line_id: LINE_3, name: "Line 3 weekdays, December", status: "published" },
  }),
  entry(4, "2024-11-30T09:30:00Z", null, {
    entity_type: "stop",
    entity_id: SODRE,
    action: "deactivated",
    snapshot: { stop_id: SODRE, name: "Cais do Sodré", latitude: 38.706, longitude: -9.145, status: "deactivated" },
  }),
];

/** A route Ticketing does not serve yet: no error envelope, as Flask or nginx answer (TD-003). */
export const notServed = (status = 404) => new Response("<!doctype html><title>Not Found</title>", { status });

/**
 * A fetch double for the staff disruption operations of core and the staff operations of Ticketing,
 * falling back to the network and schedule fixtures. `override` runs first.
 */
export function opsFetch(override?: StaffHandler) {
  return staffFetch((url, init) => {
    const custom = override?.(url, init);
    if (custom) {
      return custom;
    }
    const method = init?.method ?? "GET";
    const path = url.pathname;
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    if (url.host === "core") {
      if (path === "/api/v1/admin/disruptions") {
        if (method === "POST") {
          return json(
            {
              ...PLANNED,
              stop_ids: [],
              trip_ids: [],
              line_ids: [],
              ...body,
              disruption_id: NEW_DISRUPTION_ID,
              status: "planned",
              updated_at: "2026-12-07T10:00:00Z",
            },
            201
          );
        }
        const status = url.searchParams.get("status");
        return json({
          items: ADMIN_DISRUPTIONS.filter((d) => !status || d.status === status),
          next_cursor: null,
        });
      }
      if (path === "/api/v1/admin/audit-entries") {
        return url.searchParams.get("cursor") === "page-2"
          ? json({ items: AUDIT_PAGE_2, next_cursor: null })
          : json({ items: AUDIT_PAGE_1, next_cursor: "page-2" });
      }
      if (path === "/api/v1/admin/disruptions/preview") {
        return json({ line_ids: body.line_ids ?? [LINE_3], stop_ids: [SODRE], trip_ids: [TRIP_DELAYED] });
      }
      const match = ADMIN_DISRUPTIONS.find((d) =>
        path.startsWith(`/api/v1/admin/disruptions/${d.disruption_id}`)
      );
      if (match) {
        if (path.endsWith("/resolution")) return json({ ...match, status: "resolved" });
        if (path.endsWith("/withdrawal")) return json({ ...match, status: "withdrawn" });
        return json(method === "PATCH" ? { ...match, ...body } : match);
      }
      if (path === "/api/v1/trips" && url.searchParams.get("service_day_from") !== url.searchParams.get("service_day_to")) {
        return json({ items: DAY_TRIPS, next_cursor: null });
      }
    }
    if (url.host === "ticketing") {
      if (path === "/health") return json({ status: "ready", component: "ticketing" });
      if (path === "/api/v1/ticket-types") return json(TICKET_TYPES);
      if (path === "/api/v1/admin/ticket-types") {
        return method === "POST"
          ? json({ ...body, ticket_type_id: "9c9c9c9c-0d0d-4e1e-8f2f-3a3a3a3a3a3a", revision: 1 }, 201)
          : json(STAFF_TICKET_TYPES);
      }
      const type = STAFF_TICKET_TYPES.find((x) => path === `/api/v1/admin/ticket-types/${x.ticket_type_id}`);
      if (type) return json({ ...body, ticket_type_id: type.ticket_type_id, revision: (type.revision ?? 0) + 1 });
      if (path === "/api/v1/admin/tickets") return json({ items: [STAFF_TICKET, OTHER_TICKET], next_cursor: null });
      if (path === `/api/v1/admin/tickets/${STAFF_TICKET.ticket_id}`) return json(STAFF_TICKET);
      if (path.startsWith("/api/v1/admin/tickets/")) return errorResponse("NOT_FOUND", 404);
      if (path === "/api/v1/admin/validations") return json(HISTORY);
      if (path === `/api/v1/trips/${TRIP_TO_COME}/occupancy`) return json(occupancyOf(TRIP_TO_COME, 12, 80));
      if (path === `/api/v1/admin/trips/${TRIP_TO_COME}/occupancy`) return json(OBSERVATIONS);
      const current = /^\/api\/v1\/trips\/([^/]+)\/occupancy$/.exec(path);
      if (current) return json(occupancyOf(current[1], 0, 80));
      if (path.startsWith("/api/v1/admin/trips/")) return json([]);
      return errorResponse("NOT_FOUND", 404);
    }
    return undefined;
  });
}

export type OpsFetch = ReturnType<typeof opsFetch>;

/** Requests sent to one host, with their method, headers and parsed body. */
export function callsTo(fetchMock: OpsFetch, host: "core" | "ticketing", pathname?: string, method?: string) {
  return fetchMock.mock.calls
    .map(([input, init]) => ({
      url: new URL(String(input)),
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    }))
    .filter(({ url }) => url.host === host && url.pathname.startsWith("/api/"))
    .filter(({ url }) => !pathname || url.pathname === pathname)
    .filter((call) => !method || call.method === method);
}
