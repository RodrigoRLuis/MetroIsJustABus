import type { BackendClient } from "./client";

// Shapes of the passenger operations in contracts/openapi/ticketing-v1.yaml.

export interface Money {
  /** Integer cents. */
  amount: number;
  currency: string;
}

export interface TicketType {
  ticket_type_id: string;
  revision: number;
  name: string;
  price: Money;
  validity_minutes: number;
  permitted_journeys: number;
  conditions: string;
  active: boolean;
}

export interface Purchase {
  purchase_id: string;
  ticket_id: string;
}

export interface Ticket {
  ticket_id: string;
  ticket_type_id: string;
  revision: number;
  /** Contract enum; Web still shows an unknown value as its code (TD-003). */
  state: "issued" | "expired" | "exhausted";
  remaining_journeys: number;
  valid_from: string;
  valid_until: string;
}

/** `ValidationInput` in ticketing-v1.yaml: one boarding at a stop of a trip. */
export interface ValidationInput {
  ticket_id: string;
  trip_id: string;
  stop_id: string;
  /** The client's instant, with an explicit UTC offset; part of the request's identity. */
  validated_at: string;
}

/** `Validation` in ticketing-v1.yaml: the decision, with a reason when rejected. */
export interface Validation extends ValidationInput {
  validation_id: string;
  decision: "accepted" | "rejected";
  reason_code?: string;
}

export interface Occupancy {
  trip_id: string;
  observed_at: string;
  capacity: number;
  occupancy: number;
  available_capacity: number;
}

/**
 * The purchase contract asks Web for a 4 s per-attempt timeout and no automatic retry: the server
 * may take about 3.2 s, and only the passenger decides to retry, with the same key (TD-001).
 */
export const PURCHASE_TIMEOUT_MS = 4000;

/**
 * Ticketing may fetch the trip from core before deciding (up to about 0.9 s, add-ticket-validation), and
 * NFR-PRF-02 asks for a decision within 1 s. 2 s per attempt leaves room for both; the request is sent once,
 * and only the passenger sends it again, with the same key (TD-002 of add-web-ticket-boarding).
 */
export const VALIDATION_TIMEOUT_MS = 2000;

const id = (value: string) => encodeURIComponent(value);

/**
 * Reads use the client's consultation profile, 200 ms per attempt and one retry after 50 ms.
 * Ticket types and occupancy are public and send no token.
 */
export class TicketingClient {
  constructor(private readonly client: BackendClient) {}

  listTicketTypes(): Promise<TicketType[]> {
    return this.client.get<TicketType[]>("/api/v1/ticket-types");
  }

  purchase(token: string, ticketTypeId: string, idempotencyKey: string): Promise<Purchase> {
    return this.client.post<Purchase>(
      "/api/v1/purchases",
      { ticket_type_id: ticketTypeId },
      { token, idempotencyKey, timeoutMs: PURCHASE_TIMEOUT_MS }
    );
  }

  listTickets(token: string): Promise<Ticket[]> {
    return this.client.get<Ticket[]>("/api/v1/tickets", { token });
  }

  /** Boards with one of the passenger's tickets: 200 with an accepted or rejected decision (FR-VAL-01). */
  validate(token: string, input: ValidationInput, idempotencyKey: string): Promise<Validation> {
    return this.client.post<Validation>("/api/v1/validations", input, {
      token,
      idempotencyKey,
      timeoutMs: VALIDATION_TIMEOUT_MS,
    });
  }

  getOccupancy(tripId: string): Promise<Occupancy> {
    return this.client.get<Occupancy>(`/api/v1/trips/${id(tripId)}/occupancy`);
  }
}
