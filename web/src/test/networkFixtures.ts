import { vi } from "vitest";
import type { Disruption, Line, Stop, Trip } from "../api/coreNetwork";

// Fixtures follow the examples in contracts/schemas/*-v1.schema.json and core-v1.yaml.

export const NOW = Date.UTC(2026, 11, 7, 10, 0, 0) / 1000;
export const clock = () => NOW;

export const LINE_3 = "a5b13220-b950-4065-9009-2f59b6881e59";
export const LINE_7 = "e332e556-582d-463d-96ec-ade42bb2fb14";
export const COMERCIO = "738985b6-f41c-4484-8e96-2bc80d79c5bf";
export const SODRE = "ac755c98-3dba-4d79-ac7a-3a286d0e8c24";
export const SANTOS = "329cf1b7-fff7-4297-bc23-5323304680bb";
export const ALCANTARA = "5960491c-bd51-4170-a4c9-ecfb884e5a97";
export const TRIP_DELAYED = "5703a225-fc60-4845-a289-0cd028558b74";
export const TRIP_CANCELLED = "c1d8e2a4-7b3f-4c6e-9a10-2f4b5d6e7f80";

const stop = (stop_id: string, name: string): Stop => ({
  stop_id,
  name,
  latitude: null,
  longitude: null,
  status: "active",
  updated_at: "2026-09-15T10:00:00Z",
});

export const STOPS: Stop[] = [
  stop(ALCANTARA, "Alcântara"),
  stop(SODRE, "Cais do Sodré"),
  stop(COMERCIO, "Praça do Comércio"),
  stop(SANTOS, "Santos"),
];

export const LINES: Line[] = [
  {
    line_id: LINE_3,
    code: "3",
    name: "Praça do Comércio - Alcântara",
    status: "active",
    // Deliberately out of order: the screen must order by sequence.
    stops: [
      { sequence: 3, stop_id: SANTOS },
      { sequence: 1, stop_id: COMERCIO },
      { sequence: 4, stop_id: ALCANTARA },
      { sequence: 2, stop_id: SODRE },
    ],
    updated_at: "2026-09-15T10:05:00Z",
  },
  {
    line_id: LINE_7,
    code: "7",
    name: "Praça do Comércio - Santos",
    status: "active",
    stops: [
      { sequence: 1, stop_id: COMERCIO },
      { sequence: 2, stop_id: SODRE },
      { sequence: 3, stop_id: SANTOS },
    ],
    updated_at: "2026-09-15T10:05:00Z",
  },
];

export const DISRUPTIONS: Disruption[] = [
  {
    disruption_id: "a5cd96de-1052-4648-aa35-89cd0a0574b5",
    type: "diversion",
    status: "planned",
    description: "Santos is not served because of road works; use Cais do Sodré.",
    starts_at: "2026-12-08T06:00:00Z",
    ends_at: "2026-12-08T20:00:00Z",
    resolved_at: null,
    withdrawn_at: null,
    delay_minutes: null,
    delay_from_sequence: null,
    line_ids: [LINE_3],
    stop_ids: [SANTOS],
    trip_ids: [],
    updated_at: "2026-12-01T09:30:00Z",
  },
  {
    disruption_id: "734f6f30-64e5-4813-9e6e-2484779f4963",
    type: "delay",
    status: "active",
    description: "Line 3 trip of 07:15 is running 10 minutes late from Cais do Sodré.",
    starts_at: "2026-12-07T07:15:00Z",
    ends_at: "2026-12-07T07:45:00Z",
    resolved_at: null,
    withdrawn_at: null,
    delay_minutes: 10,
    delay_from_sequence: 2,
    line_ids: [LINE_3],
    stop_ids: [],
    trip_ids: [TRIP_DELAYED],
    updated_at: "2026-12-07T07:20:00Z",
  },
];

const tripStop = (
  sequence: number,
  stop_id: string,
  local_time: string,
  scheduled_at: string,
  expected_at = scheduled_at,
  not_served = false,
  alternative_stop_id: string | null = null
) => ({ sequence, stop_id, local_time, scheduled_at, expected_at, not_served, alternative_stop_id });

export const TRIPS: Trip[] = [
  {
    trip_id: TRIP_DELAYED,
    line_id: LINE_3,
    schedule_id: "b9be73fe-1927-4c26-b743-56d3b00fa720",
    service_day: "2026-12-07",
    status: "scheduled",
    capacity: 80,
    updated_at: "2026-12-07T07:20:00Z",
    stops: [
      tripStop(1, COMERCIO, "07:15", "2026-12-07T07:15:00Z"),
      tripStop(2, SODRE, "07:22", "2026-12-07T07:22:00Z", "2026-12-07T07:32:00Z"),
      tripStop(3, SANTOS, "07:28", "2026-12-07T07:28:00Z", "2026-12-07T07:38:00Z", true, SODRE),
      tripStop(4, ALCANTARA, "07:35", "2026-12-07T07:35:00Z", "2026-12-07T07:45:00Z"),
    ],
  },
  {
    trip_id: TRIP_CANCELLED,
    line_id: LINE_3,
    schedule_id: "b9be73fe-1927-4c26-b743-56d3b00fa720",
    service_day: "2026-12-07",
    status: "cancelled",
    capacity: 80,
    updated_at: "2026-12-06T18:00:00Z",
    stops: [
      tripStop(1, COMERCIO, "06:45", "2026-12-07T06:45:00Z"),
      tripStop(2, SODRE, "06:52", "2026-12-07T06:52:00Z"),
    ],
  },
];

export const TIMETABLE = {
  line_id: LINE_3,
  date: "2026-12-07",
  schedule_id: "b9be73fe-1927-4c26-b743-56d3b00fa720",
  trips: [
    {
      schedule_trip_id: "be9cf72e-1232-464f-aa8c-d252ae80e51b",
      departure: "07:15",
      capacity: 80,
      stop_times: [
        { sequence: 1, stop_id: COMERCIO, local_time: "07:15" },
        { sequence: 2, stop_id: SODRE, local_time: "07:22" },
      ],
    },
    {
      schedule_trip_id: "0b6d7c1e-5f4a-4e2b-8c9d-1a2b3c4d5e6f",
      departure: "23:50",
      capacity: 80,
      stop_times: [
        { sequence: 1, stop_id: COMERCIO, local_time: "23:50" },
        { sequence: 2, stop_id: SODRE, local_time: "24:35" },
      ],
    },
  ],
  notices: [DISRUPTIONS[0]],
};

export const DEPARTURES = {
  stop_id: SODRE,
  items: [
    {
      trip_id: TRIP_CANCELLED,
      line_id: LINE_3,
      sequence: 2,
      local_time: "06:52",
      scheduled_at: "2026-12-07T10:05:00Z",
      expected_at: "2026-12-07T10:05:00Z",
      status: "cancelled",
      not_served: false,
      alternative_stop_id: null,
    },
    {
      trip_id: TRIP_DELAYED,
      line_id: LINE_3,
      sequence: 2,
      local_time: "07:22",
      scheduled_at: "2026-12-07T10:12:00Z",
      expected_at: "2026-12-07T10:22:00Z",
      status: "scheduled",
      not_served: false,
      alternative_stop_id: null,
    },
    {
      trip_id: "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a",
      line_id: LINE_7,
      sequence: 2,
      local_time: "10:30",
      scheduled_at: "2026-12-07T10:30:00Z",
      expected_at: "2026-12-07T10:30:00Z",
      status: "scheduled",
      not_served: false,
      alternative_stop_id: null,
    },
  ],
};

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "X-Correlation-Id": "cid-test" },
  });

export const errorResponse = (code: string, status: number, correlationId = "cid-error") =>
  new Response(
    JSON.stringify({ error: { code, message: code, correlation_id: correlationId } }),
    { status, headers: { "Content-Type": "application/json" } }
  );

export type Handler = (url: URL) => Response | undefined;

/**
 * A fetch double answering the consultation operations of core-v1.yaml from the fixtures.
 * `override` runs first, so a test can make one operation fail or answer differently.
 */
export function networkFetch(override?: Handler) {
  return vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const custom = override?.(url);
    if (custom) {
      return custom;
    }
    const path = url.pathname;
    if (path.endsWith("/health")) {
      return json({ status: "ready", component: "core" });
    }
    if (path === "/api/v1/lines") return json({ items: LINES });
    const line = LINES.find((l) => path === `/api/v1/lines/${l.line_id}`);
    if (line) return json(line);
    if (path === `/api/v1/lines/${LINE_3}/timetable`) {
      return json({ ...TIMETABLE, date: url.searchParams.get("date") });
    }
    if (path === "/api/v1/stops") {
      const name = url.searchParams.get("name")?.toLowerCase();
      return json({ items: STOPS.filter((s) => !name || s.name.toLowerCase().includes(name)) });
    }
    if (path === `/api/v1/stops/${SODRE}/departures`) return json(DEPARTURES);
    const stopMatch = STOPS.find((s) => path === `/api/v1/stops/${s.stop_id}`);
    if (stopMatch) {
      const lineIds = LINES.filter((l) => l.stops.some((s) => s.stop_id === stopMatch.stop_id)).map(
        (l) => l.line_id
      );
      return json({ ...stopMatch, line_ids: lineIds });
    }
    if (path === "/api/v1/disruptions") {
      const lineId = url.searchParams.get("line_id");
      const stopId = url.searchParams.get("stop_id");
      return json({
        items: DISRUPTIONS.filter(
          (d) => (!lineId || d.line_ids.includes(lineId)) && (!stopId || d.stop_ids.includes(stopId))
        ),
      });
    }
    if (path === "/api/v1/trips") {
      const lineId = url.searchParams.get("line_id");
      const day = url.searchParams.get("service_day_from");
      return json({
        items: TRIPS.filter((t) => t.line_id === lineId && t.service_day === day),
        next_cursor: null,
      });
    }
    const trip = TRIPS.find((t) => path === `/api/v1/trips/${t.trip_id}`);
    if (trip) return json(trip);
    if (path.startsWith("/api/v1/lines/")) return errorResponse("LINE_NOT_FOUND", 404);
    if (path.startsWith("/api/v1/stops/")) return errorResponse("STOP_NOT_FOUND", 404);
    if (path.startsWith("/api/v1/trips/")) return errorResponse("TRIP_NOT_FOUND", 404);
    return json({ status: "ready", component: "other" });
  });
}
