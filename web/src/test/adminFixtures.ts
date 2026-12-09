import { vi } from "vitest";
import type { AdminLine, AdminStop, ScheduleDetail, ScheduleSummary } from "../api/coreAdmin";
import type { Trip } from "../api/coreNetwork";
import {
  ALCANTARA,
  COMERCIO,
  errorResponse,
  json,
  LINE_3,
  LINE_7,
  networkFetch,
  SANTOS,
  SODRE,
} from "./networkFixtures";
import { STAFF_ID, tokenFor } from "./ticketFixtures";

// Fixtures follow stop-v2, line-v2 and schedule-summary-v2 in contracts/schemas/ and the staff
// operations of core-v1.yaml. NOW is 2026-12-07T10:00:00Z (networkFixtures).

export const STAFF_TOKEN = tokenFor(STAFF_ID, "staff");
export const BELEM = "0c7d2e4f-5a6b-4c8d-9e0f-1a2b3c4d5e6f";

const stop = (stop_id: string, name: string, status: AdminStop["status"] = "active"): AdminStop => ({
  stop_id,
  name,
  latitude: 38.7,
  longitude: -9.14,
  status,
  updated_at: "2026-09-15T10:00:00Z",
});

export const ADMIN_STOPS: AdminStop[] = [
  stop(ALCANTARA, "Alcântara"),
  stop(BELEM, "Belém", "deactivated"),
  stop(SODRE, "Cais do Sodré"),
  stop(COMERCIO, "Praça do Comércio"),
  stop(SANTOS, "Santos"),
];

export const ADMIN_LINES: AdminLine[] = [
  {
    line_id: LINE_3,
    code: "3",
    name: "Praça do Comércio - Alcântara",
    status: "active",
    stops: [
      { sequence: 1, stop_id: COMERCIO, travel_minutes: 0 },
      { sequence: 2, stop_id: SODRE, travel_minutes: 4 },
      { sequence: 3, stop_id: SANTOS, travel_minutes: 9 },
    ],
    updated_at: "2026-09-15T10:05:00Z",
  },
  {
    line_id: LINE_7,
    code: "7",
    name: "Praça do Comércio - Belém",
    status: "deactivated",
    stops: [
      { sequence: 1, stop_id: COMERCIO, travel_minutes: 0 },
      { sequence: 2, stop_id: BELEM, travel_minutes: 12 },
    ],
    updated_at: "2026-10-01T09:00:00Z",
  },
];

export const DRAFT_ID = "b9be73fe-1927-4c26-b743-56d3b00fa720";
export const PUBLISHED_ID = "3c4d5e6f-7a8b-4c9d-8e0f-1a2b3c4d5e6f";

export const DRAFT: ScheduleSummary = {
  schedule_id: DRAFT_ID,
  line_id: LINE_3,
  name: "Line 3 weekdays, December",
  status: "draft",
  days_of_week: [1, 2, 3, 4, 5],
  valid_from: "2026-12-01",
  valid_to: "2026-12-31",
  priority: 0,
  updated_at: "2026-11-20T14:00:00Z",
};

export const PUBLISHED: ScheduleSummary = {
  ...DRAFT,
  schedule_id: PUBLISHED_ID,
  name: "Line 3 weekends",
  status: "published",
  days_of_week: [6, 7],
};

/** A late trip runs past midnight: its last stop time is 24:03 (00:03 on the next day). */
export const DRAFT_DETAIL: ScheduleDetail = {
  ...DRAFT,
  trips: [
    {
      schedule_trip_id: "0f0b5e0c-7d4a-4f8e-9a51-2c3e6b1d9a47",
      departure: "23:54",
      capacity: 40,
      stop_times: [
        { sequence: 1, stop_id: COMERCIO, local_time: "23:54" },
        { sequence: 2, stop_id: SODRE, local_time: "23:58" },
        { sequence: 3, stop_id: SANTOS, local_time: "24:03" },
      ],
    },
    {
      schedule_trip_id: "be9cf72e-1232-464f-aa8c-d252ae80e51b",
      departure: "07:15",
      capacity: 80,
      stop_times: [
        { sequence: 1, stop_id: COMERCIO, local_time: "07:15" },
        { sequence: 2, stop_id: SODRE, local_time: "07:19" },
        { sequence: 3, stop_id: SANTOS, local_time: "07:24" },
      ],
    },
  ],
};

export const TRIP_STARTED = "11111111-2222-4333-8444-555555555555";
export const TRIP_TO_COME = "66666666-7777-4888-9999-aaaaaaaaaaaa";
export const TRIP_CANCELLED_LATER = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff";

const trip = (
  trip_id: string,
  service_day: string,
  first: string,
  status: Trip["status"] = "scheduled",
  capacity = 80
): Trip => ({
  trip_id,
  line_id: LINE_3,
  schedule_id: DRAFT_ID,
  service_day,
  status,
  capacity,
  updated_at: "2026-12-01T09:00:00Z",
  stops: [
    {
      sequence: 1,
      stop_id: COMERCIO,
      local_time: "00:00",
      scheduled_at: first,
      expected_at: first,
      not_served: false,
      alternative_stop_id: null,
    },
  ],
});

/** 2026-12-07 in Lisbon (WET, UTC+0); NOW is 10:00Z. */
export const DAY_TRIPS: Trip[] = [
  trip(TRIP_STARTED, "2026-12-07", "2026-12-07T07:15:00Z"),
  trip(TRIP_TO_COME, "2026-12-07", "2026-12-07T18:30:00Z"),
  trip(TRIP_CANCELLED_LATER, "2026-12-07", "2026-12-07T19:30:00Z", "cancelled"),
];

/** 2027-03-28: Lisbon moves from WET to WEST at 01:00Z. */
export const DST_TRIPS: Trip[] = [
  trip("21111111-2222-4333-8444-555555555555", "2027-03-28", "2027-03-28T00:30:00Z"),
  trip("31111111-2222-4333-8444-555555555555", "2027-03-28", "2027-03-28T09:00:00Z"),
];

export type StaffHandler = (url: URL, init?: RequestInit) => Response | undefined;

/**
 * A fetch double for core's staff operations, falling back to the consultation fixtures. `override`
 * runs first, so a test can make one operation fail or answer differently.
 */
export function staffFetch(override?: StaffHandler) {
  const network = networkFetch();
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const custom = override?.(url, init);
    if (custom) {
      return custom;
    }
    const method = init?.method ?? "GET";
    const path = url.pathname;
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    if (url.host === "core" && path.startsWith("/api/v1/admin/")) {
      if (path === "/api/v1/admin/stops") {
        return method === "POST"
          ? json({ ...stop("9a9a9a9a-1b1b-4c2c-8d3d-4e4e4e4e4e4e", body.name), ...body }, 201)
          : json({ items: ADMIN_STOPS });
      }
      const stopMatch = ADMIN_STOPS.find((s) => path.startsWith(`/api/v1/admin/stops/${s.stop_id}`));
      if (stopMatch) {
        return path.endsWith("/deactivation")
          ? json({ ...stopMatch, status: "deactivated" })
          : json({ ...stopMatch, ...body });
      }
      if (path === "/api/v1/admin/lines") {
        return method === "POST"
          ? json(
              {
                line_id: "5b5b5b5b-6c6c-4d7d-8e8e-9f9f9f9f9f9f",
                code: body.code,
                name: body.name,
                status: "active",
                stops: body.stops.map((s: object, i: number) => ({ ...s, sequence: i + 1 })),
                updated_at: "2026-12-07T10:00:00Z",
              },
              201
            )
          : json({ items: ADMIN_LINES });
      }
      const lineMatch = ADMIN_LINES.find((l) => path.startsWith(`/api/v1/admin/lines/${l.line_id}`));
      if (lineMatch) {
        return path.endsWith("/deactivation")
          ? json({ ...lineMatch, status: "deactivated" })
          : json({ ...lineMatch, ...body });
      }
      if (path === "/api/v1/admin/schedules") {
        return method === "POST"
          ? json({ ...DRAFT_DETAIL, ...body, trips: DRAFT_DETAIL.trips }, 201)
          : json({ items: [DRAFT, PUBLISHED] });
      }
      if (path === `/api/v1/admin/schedules/${DRAFT_ID}`) return json(DRAFT_DETAIL);
      if (path === `/api/v1/admin/schedules/${DRAFT_ID}/publication`) {
        return json({ ...DRAFT, status: "published" });
      }
      if (path === `/api/v1/admin/schedules/${DRAFT_ID}/withdrawal`) {
        return json({ ...DRAFT, status: "withdrawn" });
      }
      const tripMatch = [...DAY_TRIPS, ...DST_TRIPS].find(
        (t) => path === `/api/v1/admin/trips/${t.trip_id}/capacity`
      );
      if (tripMatch) return json({ ...tripMatch, capacity: body.capacity });
      return errorResponse("NOT_FOUND", 404);
    }
    if (url.host === "core" && path === "/api/v1/trips") {
      const day = url.searchParams.get("service_day_from");
      return json({
        items: [...DAY_TRIPS, ...DST_TRIPS].filter((t) => t.service_day === day),
        next_cursor: null,
      });
    }
    return network(input, init);
  });
}

export type StaffFetch = ReturnType<typeof staffFetch>;

/** Requests to core's staff operations, with their method, headers and parsed body. */
export function adminCalls(fetchMock: StaffFetch, pathname?: string, method?: string) {
  return fetchMock.mock.calls
    .map(([input, init]) => ({
      url: new URL(String(input)),
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    }))
    .filter(({ url }) => url.host === "core" && url.pathname.startsWith("/api/v1/admin/"))
    .filter(({ url }) => !pathname || url.pathname === pathname)
    .filter((call) => !method || call.method === method);
}
