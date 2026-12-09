import type { BackendClient } from "./client";

// Shapes of contracts/schemas/*-v1.schema.json and the consultation operations of core-v1.yaml.

export interface LineStop {
  sequence: number;
  stop_id: string;
}

export interface Line {
  line_id: string;
  code: string;
  name: string;
  status: "active" | "deactivated";
  stops: LineStop[];
  updated_at: string;
}

export interface Stop {
  stop_id: string;
  name: string;
  latitude: number | null;
  longitude: number | null;
  status: "active" | "deactivated";
  updated_at: string;
}

export interface StopDetail extends Stop {
  line_ids: string[];
}

export interface Departure {
  trip_id: string;
  line_id: string;
  sequence: number;
  local_time: string;
  scheduled_at: string;
  expected_at: string;
  status: "scheduled" | "cancelled";
  not_served: boolean;
  alternative_stop_id: string | null;
}

export interface DepartureList {
  stop_id: string;
  items: Departure[];
}

export interface TemplateStopTime {
  sequence: number;
  /** The stop at this position of the line when core computed the timetable. */
  stop_id: string;
  local_time: string;
}

export interface TemplateTrip {
  schedule_trip_id: string;
  /** Departure from the first stop, 00:00 to 23:59 of the service day. */
  departure: string;
  capacity: number;
  stop_times: TemplateStopTime[];
}

export type DisruptionType = "delay" | "cancellation" | "diversion";
export type DisruptionStatus = "planned" | "active" | "resolved" | "withdrawn";

export interface Disruption {
  disruption_id: string;
  type: DisruptionType;
  status: DisruptionStatus;
  description: string;
  starts_at: string;
  ends_at: string | null;
  resolved_at: string | null;
  withdrawn_at: string | null;
  delay_minutes: number | null;
  delay_from_sequence: number | null;
  line_ids: string[];
  stop_ids: string[];
  trip_ids: string[];
  updated_at: string;
}

export interface Timetable {
  line_id: string;
  date: string;
  schedule_id: string | null;
  trips: TemplateTrip[];
  notices: Disruption[];
}

export interface TripStop {
  sequence: number;
  stop_id: string;
  local_time: string;
  scheduled_at: string;
  expected_at: string;
  not_served: boolean;
  alternative_stop_id: string | null;
}

export interface Trip {
  trip_id: string;
  line_id: string;
  schedule_id: string;
  service_day: string;
  status: "scheduled" | "cancelled" | "withdrawn";
  capacity: number;
  updated_at: string;
  stops: TripStop[];
}

interface ItemList<T> {
  items: T[];
}

interface TripPage extends ItemList<Trip> {
  next_cursor: string | null;
}

// A line's trips for one day fit in a few pages; the cap stops a misbehaving cursor from looping.
const TRIP_PAGE_LIMIT = 500;
const MAX_TRIP_PAGES = 5;

export function withQuery(path: string, query: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(query)) {
    if (value !== undefined && value !== "") {
      params.set(name, String(value));
    }
  }
  const search = params.toString();
  return search ? `${path}?${search}` : path;
}

const id = (value: string) => encodeURIComponent(value);

/** Milliseconds since the epoch of a contract `utc_instant`, with or without fractional seconds. */
export const instant = (value: string) => Date.parse(value);

/**
 * Public consultation reads (FR-INF-09): no token is sent. Every call uses the client's consultation
 * profile, 200 ms per attempt and one retry after 50 ms (config.yaml, NFR-COM-05).
 */
export class CoreNetworkClient {
  constructor(private readonly client: BackendClient) {}

  async listLines(): Promise<Line[]> {
    return (await this.client.get<ItemList<Line>>("/api/v1/lines")).items;
  }

  getLine(lineId: string): Promise<Line> {
    return this.client.get<Line>(`/api/v1/lines/${id(lineId)}`);
  }

  getLineTimetable(lineId: string, date: string): Promise<Timetable> {
    return this.client.get<Timetable>(withQuery(`/api/v1/lines/${id(lineId)}/timetable`, { date }));
  }

  async listStops(name?: string): Promise<Stop[]> {
    return (await this.client.get<ItemList<Stop>>(withQuery("/api/v1/stops", { name }))).items;
  }

  getStop(stopId: string): Promise<StopDetail> {
    return this.client.get<StopDetail>(`/api/v1/stops/${id(stopId)}`);
  }

  listStopDepartures(stopId: string, limit = 10): Promise<DepartureList> {
    return this.client.get<DepartureList>(
      withQuery(`/api/v1/stops/${id(stopId)}/departures`, { limit })
    );
  }

  async listDisruptions(filter: { lineId?: string; stopId?: string } = {}): Promise<Disruption[]> {
    const path = withQuery("/api/v1/disruptions", {
      line_id: filter.lineId,
      stop_id: filter.stopId,
    });
    return (await this.client.get<ItemList<Disruption>>(path)).items;
  }

  getTrip(tripId: string): Promise<Trip> {
    return this.client.get<Trip>(`/api/v1/trips/${id(tripId)}`);
  }

  async listTripsForDay(lineId: string, serviceDay: string): Promise<Trip[]> {
    const { trips } = await this.listTripsInRange({ lineId, from: serviceDay, to: serviceDay });
    // Ordered by departure from the first stop, not by updated_at as the endpoint returns them.
    return trips.sort((a, b) => instant(a.stops[0].scheduled_at) - instant(b.stops[0].scheduled_at));
  }

  /**
   * Trips of the service days from `from` to `to`, inclusive, optionally of one line. Reads at most
   * MAX_TRIP_PAGES pages; `truncated` says more remained (TD-006 of add-web-staff-operations).
   */
  async listTripsInRange(range: {
    lineId?: string;
    from: string;
    to: string;
  }): Promise<{ trips: Trip[]; truncated: boolean }> {
    const trips: Trip[] = [];
    let cursor: string | undefined;
    for (let page = 0; page < MAX_TRIP_PAGES; page += 1) {
      const result = await this.client.get<TripPage>(
        withQuery("/api/v1/trips", {
          line_id: range.lineId,
          service_day_from: range.from,
          service_day_to: range.to,
          limit: TRIP_PAGE_LIMIT,
          cursor,
        })
      );
      // A trip updated while paging comes back on a later page with a newer snapshot (TD-014).
      // Instants are compared parsed: `utc_instant` allows fractional seconds, so text order is wrong.
      for (const trip of result.items) {
        const known = trips.findIndex((t) => t.trip_id === trip.trip_id);
        if (known === -1) {
          trips.push(trip);
        } else if (instant(trip.updated_at) >= instant(trips[known].updated_at)) {
          trips[known] = trip;
        }
      }
      if (!result.next_cursor) {
        return { trips, truncated: false };
      }
      cursor = result.next_cursor;
    }
    return { trips, truncated: true };
  }
}
