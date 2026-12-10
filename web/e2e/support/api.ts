import { expect, type APIRequestContext, type APIResponse } from "@playwright/test";
import { randomBytes, randomUUID } from "node:crypto";

/** Paths through the web container's proxy, the same ones the app calls (ADR-003). */
export const CORE = "/api/core/api/v1";
export const TICKETING = "/api/ticketing/api/v1";
export const NOTIFICATION = "/api/notification/api/v1";

/** A short suffix that keeps each run's data apart from earlier runs on the same stack (TD-003). */
export const runId = () => randomBytes(3).toString("hex");

export interface Credentials {
  email: string;
  password: string;
}

/** The staff account that sets up data. CI creates it with the bootstrap command before the run (TD-004). */
export function staffCredentials(): Credentials {
  const email = process.env.E2E_STAFF_EMAIL;
  const password = process.env.E2E_STAFF_PASSWORD;
  if (!email || !password) {
    throw new Error("E2E_STAFF_EMAIL and E2E_STAFF_PASSWORD must be set to run the journeys.");
  }
  return { email, password };
}

/** A fresh passenger identity. The password is random and never printed. */
export function newPassenger(): Credentials & { displayName: string } {
  const id = runId();
  return {
    email: `e2e-${id}-${randomUUID()}@example.org`,
    password: randomBytes(12).toString("hex"),
    displayName: `E2E passenger ${id}`,
  };
}

async function body<T>(response: APIResponse, what: string): Promise<T> {
  // The response text names the error code and correlation id when setup fails.
  expect(response.ok(), `${what}: ${response.status()} ${await response.text()}`).toBe(true);
  return (await response.json()) as T;
}

export async function signInToken(request: APIRequestContext, credentials: Credentials): Promise<string> {
  const session = await body<{ access_token: string }>(
    await request.post(`${CORE}/sessions`, { data: credentials }),
    "sign-in"
  );
  return session.access_token;
}

export async function registerPassenger(request: APIRequestContext, passenger: ReturnType<typeof newPassenger>) {
  await body(
    await request.post(`${CORE}/accounts`, {
      data: { email: passenger.email, password: passenger.password, display_name: passenger.displayName },
    }),
    "passenger registration"
  );
}

/** A staff-authenticated client for the admin endpoints of core and ticketing. */
export class StaffApi {
  constructor(
    private readonly request: APIRequestContext,
    private readonly token: string
  ) {}

  static async signIn(request: APIRequestContext) {
    return new StaffApi(request, await signInToken(request, staffCredentials()));
  }

  private headers(idempotent = false): Record<string, string> {
    const headers: Record<string, string> = { Authorization: `Bearer ${this.token}` };
    if (idempotent) {
      headers["Idempotency-Key"] = randomUUID();
    }
    return headers;
  }

  async post<T>(path: string, data: unknown, what: string, idempotent = false): Promise<T> {
    return body<T>(await this.request.post(path, { data, headers: this.headers(idempotent) }), what);
  }

  async createStop(name: string, latitude: number, longitude: number) {
    return this.post<{ stop_id: string }>(`${CORE}/admin/stops`, { name, latitude, longitude }, "stop");
  }

  async createLine(code: string, name: string, stops: Array<{ stop_id: string; travel_minutes: number }>) {
    return this.post<{ line_id: string }>(`${CORE}/admin/lines`, { code, name, stops }, "line");
  }

  async registerLineCancellation(lineId: string, description: string, startsAt: Date, endsAt: Date) {
    return this.post<{ disruption_id: string }>(
      `${CORE}/admin/disruptions`,
      {
        type: "cancellation",
        description,
        starts_at: startsAt.toISOString().replace(/\.\d{3}Z$/, "Z"),
        ends_at: endsAt.toISOString().replace(/\.\d{3}Z$/, "Z"),
        line_ids: [lineId],
      },
      "disruption",
      true
    );
  }

  async createTicketType(name: string) {
    return this.post<{ ticket_type_id: string }>(
      `${TICKETING}/admin/ticket-types`,
      {
        name,
        price: { amount: 160, currency: "EUR" },
        validity_minutes: 60,
        permitted_journeys: 1,
        conditions: "End-to-end test ticket",
        active: true,
      },
      "ticket type",
      true
    );
  }
}

export interface SeededNetwork {
  lineId: string;
  lineCode: string;
  lineName: string;
  stopNames: [string, string, string];
}

/** Yyyy-mm-dd of `date` in Lisbon, where schedule windows are counted. */
export function lisbonDate(date: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Lisbon" }).format(date);
}

/**
 * Three stops, one line through them and a published schedule from today for a week, with departures spread
 * over the day so trips exist whatever the time of the run (TD-003). Names carry the run id.
 */
export async function seedNetwork(staff: StaffApi): Promise<SeededNetwork> {
  const id = runId();
  const stopNames: [string, string, string] = [`E2E ${id} Terminal`, `E2E ${id} Market`, `E2E ${id} Harbour`];
  const stops = [];
  for (const [index, name] of stopNames.entries()) {
    stops.push(await staff.createStop(name, 38.7 + index / 100, -9.14 - index / 100));
  }
  const lineCode = `E2E-${id}`;
  const lineName = `${stopNames[0]} - ${stopNames[2]}`;
  const line = await staff.createLine(
    lineCode,
    lineName,
    stops.map((stop, index) => ({ stop_id: stop.stop_id, travel_minutes: index * 10 }))
  );

  const today = new Date();
  const schedule = await staff.post<{ schedule_id: string }>(
    `${CORE}/admin/schedules`,
    {
      line_id: line.line_id,
      name: `E2E ${id} every day`,
      days_of_week: [1, 2, 3, 4, 5, 6, 7],
      valid_from: lisbonDate(today),
      valid_to: lisbonDate(new Date(today.getTime() + 7 * 24 * 3600 * 1000)),
      priority: 0,
      trips: ["06:00", "10:00", "14:00", "18:00", "22:00", "23:45"].map((departure) => ({ departure, capacity: 50 })),
    },
    "schedule"
  );
  await staff.post(`${CORE}/admin/schedules/${schedule.schedule_id}/publication`, {}, "schedule publication");
  return { lineId: line.line_id, lineCode, lineName, stopNames };
}
