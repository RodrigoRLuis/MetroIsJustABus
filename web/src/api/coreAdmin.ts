import type { BackendClient } from "./client";
import type { Account, RegisterAccountInput } from "./coreAccounts";
import { type Disruption, type DisruptionStatus, type TemplateTrip, type Trip, withQuery } from "./coreNetwork";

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

export interface DiversionStop {
  stop_id: string;
  alternative_stop_id: string | null;
}

/** `DisruptionInput` of core-v1.yaml: the scope a type allows (TD-005 of add-web-staff-operations). */
export interface DisruptionInput {
  type: Disruption["type"];
  description: string;
  starts_at: string;
  ends_at: string | null;
  line_ids?: string[];
  trip_ids?: string[];
  stops?: DiversionStop[];
  delay_minutes?: number;
  delay_from_sequence?: number;
}

export type DisruptionUpdate = Partial<Pick<DisruptionInput, "description" | "ends_at" | "delay_minutes">>;

export interface DisruptionPreview {
  line_ids: string[];
  stop_ids: string[];
  trip_ids: string[];
}

export interface DisruptionFilter {
  status?: DisruptionStatus;
  lineId?: string;
  from?: string;
  until?: string;
  limit?: number;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

// contracts/schemas/audit-entry-v1.schema.json (FR-HIS-03).
export type AuditEntityType = "stop" | "line" | "schedule" | "trip" | "disruption";
export const AUDIT_ENTITY_TYPES: AuditEntityType[] = ["stop", "line", "schedule", "trip", "disruption"];
export type AuditAction =
  | "created"
  | "updated"
  | "deactivated"
  | "published"
  | "withdrawn"
  | "capacity_overridden"
  | "registered"
  | "resolved";

export interface AuditEntry {
  audit_entry_id: string;
  occurred_at: string;
  /** The acting staff account's id only; null once anonymised two years after occurred_at. */
  actor_account_id: string | null;
  entity_type: AuditEntityType;
  entity_id: string;
  action: AuditAction;
  correlation_id: string;
  /** The response body of the change: a stop, line, schedule, trip or disruption. */
  snapshot: Record<string, unknown>;
}

export interface AuditFilter {
  /** Inclusive UTC instant. */
  from?: string;
  /** Exclusive UTC instant. */
  until?: string;
  entityType?: AuditEntityType;
  entityId?: string;
  actorAccountId?: string;
  limit?: number;
}

/**
 * A publication writes up to 7 days of trips in one transaction (ADR-017); staff writes still wait
 * 10 s per attempt. They are never retried by the client: only staff decide to send them again (TD-002).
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

  listDisruptions(token: string, filter: DisruptionFilter, cursor?: string): Promise<Page<Disruption>> {
    const path = withQuery("/api/v1/admin/disruptions", {
      status: filter.status,
      line_id: filter.lineId,
      from: filter.from,
      until: filter.until,
      limit: filter.limit,
      cursor,
    });
    return this.client.get<Page<Disruption>>(path, { token });
  }

  /** The audit trail of staff changes, newest first (FR-HIS-03, `listAuditEntries` in core-v1.yaml). */
  listAuditEntries(token: string, filter: AuditFilter, cursor?: string): Promise<Page<AuditEntry>> {
    const path = withQuery("/api/v1/admin/audit-entries", {
      from: filter.from,
      until: filter.until,
      entity_type: filter.entityType,
      entity_id: filter.entityId,
      actor_account_id: filter.actorAccountId,
      limit: filter.limit,
      cursor,
    });
    return this.client.get<Page<AuditEntry>>(path, { token });
  }

  getDisruption(token: string, disruptionId: string): Promise<Disruption> {
    return this.client.get<Disruption>(`/api/v1/admin/disruptions/${id(disruptionId)}`, { token });
  }

  /** No side effects in core, but it computes like a registration, so it gets the write timeout. */
  previewDisruption(token: string, input: DisruptionInput): Promise<DisruptionPreview> {
    return this.write("post", "/api/v1/admin/disruptions/preview", token, input);
  }

  /** The key is kept for the unchanged draft, so sending it again registers once (TD-002). */
  registerDisruption(token: string, input: DisruptionInput, idempotencyKey: string): Promise<Disruption> {
    return this.client.post<Disruption>("/api/v1/admin/disruptions", input, {
      token,
      idempotencyKey,
      timeoutMs: STAFF_WRITE_TIMEOUT_MS,
    });
  }

  updateDisruption(token: string, disruptionId: string, input: DisruptionUpdate): Promise<Disruption> {
    return this.write("patch", `/api/v1/admin/disruptions/${id(disruptionId)}`, token, input);
  }

  resolveDisruption(token: string, disruptionId: string): Promise<Disruption> {
    return this.write("post", `/api/v1/admin/disruptions/${id(disruptionId)}/resolution`, token, {});
  }

  withdrawDisruption(token: string, disruptionId: string): Promise<Disruption> {
    return this.write("post", `/api/v1/admin/disruptions/${id(disruptionId)}/withdrawal`, token, {});
  }

  overrideCapacity(token: string, tripId: string, capacity: number): Promise<Trip> {
    return this.write("put", `/api/v1/admin/trips/${id(tripId)}/capacity`, token, { capacity });
  }

  /** Every active staff account, oldest first, in one page (TD-004 of add-staff-account-creation). */
  async listStaffAccounts(token: string): Promise<Account[]> {
    return (await this.client.get<ItemList<Account>>("/api/v1/admin/accounts?role=staff", { token })).items;
  }

  /**
   * No Idempotency-Key: core keeps emails unique, so sending it again answers 409 instead of creating
   * a second account (TD-003).
   */
  createStaffAccount(token: string, input: RegisterAccountInput): Promise<Account> {
    return this.write("post", "/api/v1/admin/accounts", token, input);
  }
}
