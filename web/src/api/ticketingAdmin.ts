import { type ApiError, type BackendClient } from "./client";
import { STAFF_WRITE_TIMEOUT_MS, type Page } from "./coreAdmin";
import { withQuery } from "./coreNetwork";
import type { Money, Occupancy, Ticket, TicketType } from "./ticketing";

// Shapes of the staff operations in contracts/openapi/ticketing-v1.yaml.

/** `TypeInput`: the full terms of a ticket type; a `PUT` publishes them as a new revision. */
export interface TicketTypeInput {
  name: string;
  price: Money;
  validity_minutes: number;
  permitted_journeys: number;
  conditions: string;
  active: boolean;
}

/** A type without a published revision carries only its id and status (`StaffTicketTypes`). */
export interface UnpublishedTicketType {
  ticket_type_id: string;
  active: boolean;
  revision: null;
}

export type StaffTicketType = TicketType | UnpublishedTicketType;

export const isPublished = (type: StaffTicketType): type is TicketType => type.revision !== null;

export interface StaffTicket extends Ticket {
  account_id: string;
  purchased_at: string;
}

export interface TicketFilter {
  ticketTypeId?: string;
  accountId?: string;
  state?: Ticket["state"];
  from?: string;
  until?: string;
}

export interface Validation {
  validation_id: string;
  ticket_id: string;
  trip_id: string;
  stop_id: string;
  validated_at: string;
  decision: "accepted" | "rejected";
  reason_code?: string;
}

export interface ValidationHistory {
  validations: Validation[];
  next_cursor: string | null;
  accepted_count: number;
  rejected_count: number;
}

export interface ValidationFilter {
  ticketId?: string;
  ticketTypeId?: string;
  lineId?: string;
  tripId?: string;
  stopId?: string;
  from?: string;
  until?: string;
  limit?: number;
}

/**
 * Ticketing answers every route it serves with the contract's error envelope. A planned route it does
 * not serve yet answers 404, or 405 when another method of the path is served, without the envelope,
 * which the client reads as `HTTP_ERROR` (TD-003 of add-web-staff-operations).
 */
export function isNotServedYet(error: ApiError): boolean {
  return (error.status === 404 || error.status === 405) && error.code === "HTTP_ERROR";
}

const id = (value: string) => encodeURIComponent(value);

/**
 * Staff operations of Ticketing (FR-TKT-01, FR-TKT-10, FR-VAL-09, FR-OCC-04). Every call sends the
 * staff token and Ticketing checks the role itself. Reads keep the consultation profile; writes wait
 * 10 s and are never retried by the client (TD-002).
 */
export class TicketingAdminClient {
  constructor(private readonly client: BackendClient) {}

  /** Planned in the contract (#90): includes inactive types. */
  listTicketTypes(token: string): Promise<StaffTicketType[]> {
    return this.client.get<StaffTicketType[]>("/api/v1/admin/ticket-types", { token });
  }

  /** The public catalogue, active types only: the fallback while the staff list is not served. */
  listPublicTicketTypes(): Promise<TicketType[]> {
    return this.client.get<TicketType[]>("/api/v1/ticket-types");
  }

  /** The key is kept for the unchanged draft, so sending it again creates once (TD-002). */
  createTicketType(token: string, input: TicketTypeInput, idempotencyKey: string): Promise<TicketType> {
    return this.client.post<TicketType>("/api/v1/admin/ticket-types", input, {
      token,
      idempotencyKey,
      timeoutMs: STAFF_WRITE_TIMEOUT_MS,
    });
  }

  replaceTicketType(token: string, ticketTypeId: string, input: TicketTypeInput): Promise<TicketType> {
    return this.client.put<TicketType>(`/api/v1/admin/ticket-types/${id(ticketTypeId)}`, input, {
      token,
      timeoutMs: STAFF_WRITE_TIMEOUT_MS,
    });
  }

  /** Planned in the contract (#125). */
  listTickets(token: string, filter: TicketFilter, cursor?: string): Promise<Page<StaffTicket>> {
    const path = withQuery("/api/v1/admin/tickets", {
      ticket_type_id: filter.ticketTypeId,
      account_id: filter.accountId,
      state: filter.state,
      from: filter.from,
      until: filter.until,
      cursor,
    });
    return this.client.get<Page<StaffTicket>>(path, { token });
  }

  /** Planned in the contract (#125). */
  getTicket(token: string, ticketId: string): Promise<StaffTicket> {
    return this.client.get<StaffTicket>(`/api/v1/admin/tickets/${id(ticketId)}`, { token });
  }

  listValidations(token: string, filter: ValidationFilter, cursor?: string): Promise<ValidationHistory> {
    const path = withQuery("/api/v1/admin/validations", {
      ticket_id: filter.ticketId,
      ticket_type_id: filter.ticketTypeId,
      line_id: filter.lineId,
      trip_id: filter.tripId,
      stop_id: filter.stopId,
      from: filter.from,
      until: filter.until,
      limit: filter.limit,
      cursor,
    });
    return this.client.get<ValidationHistory>(path, { token });
  }

  /** Current occupancy is public; the observations are staff only. */
  getOccupancy(tripId: string): Promise<Occupancy> {
    return this.client.get<Occupancy>(`/api/v1/trips/${id(tripId)}/occupancy`);
  }

  listOccupancyHistory(token: string, tripId: string): Promise<Occupancy[]> {
    return this.client.get<Occupancy[]>(`/api/v1/admin/trips/${id(tripId)}/occupancy`, { token });
  }
}
