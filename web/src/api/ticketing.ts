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

  getOccupancy(tripId: string): Promise<Occupancy> {
    return this.client.get<Occupancy>(`/api/v1/trips/${id(tripId)}/occupancy`);
  }
}
