import type { BackendClient } from "./client";
import type { TemplateTrip, Trip } from "./coreNetwork";

// Shapes of the staff operations in contracts/openapi/core-v1.yaml and of stop-v2, line-v2 and
// schedule-summary-v2 in contracts/schemas/.

export type NetworkStatus = "active" | "deactivated";

export interface AdminStop {
  stop_id: string;
  name: string;
  latitude: number;
  longitude: number;
  status: NetworkStatus;
  updated_at: string;
}

export interface StopInput {
  name: string;
  latitude: number;
  longitude: number;
}

export interface LineStopInput {
  stop_id: string;
  /** Minutes from the line's first stop: 0 first, never decreasing, at most 1440. */
  travel_minutes: number;
}

export interface AdminLine {
  line_id: string;
  code: string;
  name: string;
  status: NetworkStatus;
  stops: Array<LineStopInput & { sequence: number }>;
  updated_at: string;
}

export interface LineInput {
  code: string;
  name: string;
  stops: LineStopInput[];
}

/** A line's code is fixed at creation (TD-011 of add-network-management). */
export type LineUpdate = Partial<Omit<LineInput, "code">>;

export type ScheduleStatus = "draft" | "published" | "withdrawn";

export interface ScheduleSummary {
  schedule_id: string;
  line_id: string;
  name: string;
  status: ScheduleStatus;
  /** ISO weekdays, 1 (Monday) to 7 (Sunday). */
  days_of_week: number[];
  valid_from: string;
  valid_to: string;
  priority: number;
  updated_at: string;
}

export interface ScheduleDetail extends ScheduleSummary {
  trips: TemplateTrip[];
}

export interface ScheduleInput {
  line_id: string;
  name: string;
  days_of_week: number[];
  valid_from: string;
  valid_to: string;
  priority: number;
  trips: Array<{ departure: string; capacity: number }>;
}

/**
 * A publication writes up to 90 days of trips in one transaction, so staff writes wait 10 s per
 * attempt. They are never retried by the client: only staff decide to send them again (TD-002).
 */
export const STAFF_WRITE_TIMEOUT_MS = 10_000;

interface ItemList<T> {
  items: T[];
}

const id = (value: string) => encodeURIComponent(value);

/**
 * Staff operations on the network, schedules and trip capacity (FR-NET-01 to FR-NET-04, FR-OCC-01).
 * Every call sends the staff token; core decides whether the role may do it (TD-001). Reads keep the
 * client's consultation profile, 200 ms per attempt and one retry after 50 ms.
 */
export class CoreAdminClient {
  constructor(private readonly client: BackendClient) {}

  private write<T>(method: "post" | "patch" | "put", path: string, token: string, body: unknown) {
    return this.client[method]<T>(path, body, { token, timeoutMs: STAFF_WRITE_TIMEOUT_MS });
  }

  async listStops(token: string): Promise<AdminStop[]> {
    return (await this.client.get<ItemList<AdminStop>>("/api/v1/admin/stops", { token })).items;
  }

  createStop(token: string, input: StopInput): Promise<AdminStop> {
    return this.write("post", "/api/v1/admin/stops", token, input);
  }

  updateStop(token: string, stopId: string, input: Partial<StopInput>): Promise<AdminStop> {
    return this.write("patch", `/api/v1/admin/stops/${id(stopId)}`, token, input);
  }

  deactivateStop(token: string, stopId: string): Promise<AdminStop> {
    return this.write("post", `/api/v1/admin/stops/${id(stopId)}/deactivation`, token, {});
  }

  async listLines(token: string): Promise<AdminLine[]> {
    return (await this.client.get<ItemList<AdminLine>>("/api/v1/admin/lines", { token })).items;
  }

  createLine(token: string, input: LineInput): Promise<AdminLine> {
    return this.write("post", "/api/v1/admin/lines", token, input);
  }

  updateLine(token: string, lineId: string, input: LineUpdate): Promise<AdminLine> {
    return this.write("patch", `/api/v1/admin/lines/${id(lineId)}`, token, input);
  }

  deactivateLine(token: string, lineId: string): Promise<AdminLine> {
    return this.write("post", `/api/v1/admin/lines/${id(lineId)}/deactivation`, token, {});
  }

  async listSchedules(token: string, lineId?: string): Promise<ScheduleSummary[]> {
    const path = lineId
      ? `/api/v1/admin/schedules?line_id=${id(lineId)}`
      : "/api/v1/admin/schedules";
    return (await this.client.get<ItemList<ScheduleSummary>>(path, { token })).items;
  }

  getSchedule(token: string, scheduleId: string): Promise<ScheduleDetail> {
    return this.client.get<ScheduleDetail>(`/api/v1/admin/schedules/${id(scheduleId)}`, { token });
  }

  createSchedule(token: string, input: ScheduleInput): Promise<ScheduleDetail> {
    return this.write("post", "/api/v1/admin/schedules", token, input);
  }

  publishSchedule(token: string, scheduleId: string): Promise<ScheduleSummary> {
    return this.write("post", `/api/v1/admin/schedules/${id(scheduleId)}/publication`, token, {});
  }

  withdrawSchedule(token: string, scheduleId: string): Promise<ScheduleSummary> {
    return this.write("post", `/api/v1/admin/schedules/${id(scheduleId)}/withdrawal`, token, {});
  }

  overrideCapacity(token: string, tripId: string, capacity: number): Promise<Trip> {
    return this.write("put", `/api/v1/admin/trips/${id(tripId)}/capacity`, token, { capacity });
  }
}
