import { render } from "@testing-library/react";
import { vi } from "vitest";
import { App } from "../App";
import type { Notification, NotificationPage, Subscription, TimeWindow } from "../api/notification";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import {
  clock,
  DISRUPTIONS,
  errorResponse,
  json,
  LINE_3,
  LINES,
  SODRE,
  STOPS,
  TRIP_DELAYED,
  TRIPS,
} from "./networkFixtures";
import { ticketingFetch } from "./ticketFixtures";

export const SUB_LINE: Subscription = {
  subscription_id: "5a3c1e7d-2f4b-4d6a-8c9e-1b0a2d3c4e5f",
  target_type: "line",
  target_id: LINE_3,
  active: true,
  created_at: "2026-12-06T09:00:00Z",
  updated_at: "2026-12-06T09:00:00Z",
};
export const SUB_STOP: Subscription = {
  subscription_id: "2b0d7f5e-9c1a-4c55-8f0e-6a3b1d2c4e5f",
  target_type: "stop",
  target_id: SODRE,
  active: false,
  created_at: "2026-12-05T09:00:00Z",
  updated_at: "2026-12-06T18:00:00Z",
};
export const SUB_TRIP: Subscription = {
  subscription_id: "9f8e7d6c-5b4a-4392-8170-6f5e4d3c2b1a",
  target_type: "trip",
  target_id: TRIP_DELAYED,
  active: true,
  created_at: "2026-12-04T09:00:00Z",
  updated_at: "2026-12-04T09:00:00Z",
};

const notificationOf = (
  n: number,
  change_type: string,
  event_type: Notification["event_type"],
  snapshot: Record<string, unknown>
): Notification => ({
  notification_id: `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`,
  event_type,
  change_type,
  event_version: 1,
  occurred_at: "2026-12-07T07:20:00Z",
  delivered_at: "2026-12-07T07:20:41.512304Z",
  read_at: null,
  snapshot,
});

/** One notification of each snapshot kind, from the contract's examples and the core fixtures. */
export const NOTIFICATIONS: Notification[] = [
  notificationOf(1, "core.trip.delayed", "delay", {
    ...TRIPS[0],
    cause_disruption_id: DISRUPTIONS[1].disruption_id,
  }),
  notificationOf(2, "core.disruption.registered", "diversion", { ...DISRUPTIONS[0] }),
  notificationOf(3, "core.schedule.published", "schedule_change", {
    schedule_id: "b9be73fe-1927-4c26-b743-56d3b00fa720",
    line_id: LINE_3,
    name: "Winter weekdays",
    status: "published",
    days_of_week: [1, 2, 3, 4, 5],
    valid_from: "2026-12-14",
    valid_to: "2027-03-20",
    priority: 1,
    outdated: false,
    updated_at: "2026-12-07T07:00:00Z",
  }),
  notificationOf(4, "core.line.updated", "schedule_change", { ...LINES[0] }),
  notificationOf(5, "core.stop.deactivated", "schedule_change", {
    ...STOPS[0],
    status: "deactivated",
  }),
];

export { notificationOf };

interface Server {
  subscriptions?: Subscription[];
  preferences?: string[];
  timeWindows?: TimeWindow[];
  /** Pages by cursor; "" is the first page. */
  pages?: Record<string, NotificationPage>;
  /** The unread count; marking read up to an instant sets it to 0. */
  unread?: number;
}

export type NotificationHandler = (url: URL, init?: RequestInit) => Response | undefined;

/**
 * A fetch double for Notification's passenger operations that behaves like the service: a repeated
 * subscribe answers 409 and a removed subscription 404. Other hosts fall back to the ticketing and
 * core fixtures. `override` runs first, so a test can make one operation fail or answer differently.
 */
export function notificationFetch(server: Server = {}, override?: NotificationHandler) {
  const others = ticketingFetch();
  const store = {
    subscriptions: [...(server.subscriptions ?? [])],
    preferences: [...(server.preferences ?? ["delay", "cancellation", "diversion", "schedule_change"])],
    timeWindows: [...(server.timeWindows ?? [])] as TimeWindow[],
    unread: server.unread ?? 0,
  };
  let created = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    if (url.host !== "notification") {
      return others(input, init);
    }
    const custom = override?.(url, init);
    if (custom) {
      return custom;
    }
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    const path = url.pathname;
    if (path === "/health") return json({ status: "ready", component: "notification" });
    if (path === "/api/v1/subscriptions" && method === "GET") {
      return json({ items: store.subscriptions });
    }
    if (path === "/api/v1/subscriptions" && method === "POST") {
      if (store.subscriptions.some((s) => s.target_type === body.target_type && s.target_id === body.target_id)) {
        return errorResponse("SUBSCRIPTION_ALREADY_EXISTS", 409);
      }
      created += 1;
      const subscription: Subscription = {
        subscription_id: `11111111-1111-4111-8111-${String(created).padStart(12, "0")}`,
        target_type: body.target_type,
        target_id: body.target_id,
        active: true,
        created_at: "2026-12-07T10:00:00Z",
        updated_at: "2026-12-07T10:00:00Z",
      };
      store.subscriptions.unshift(subscription);
      return json(subscription, 201);
    }
    const item = store.subscriptions.find((s) => path === `/api/v1/subscriptions/${s.subscription_id}`);
    if (path.startsWith("/api/v1/subscriptions/")) {
      if (!item) return errorResponse("SUBSCRIPTION_NOT_FOUND", 404);
      if (method === "PATCH") {
        item.active = body.active;
        return json({ ...item });
      }
      if (method === "DELETE") {
        store.subscriptions = store.subscriptions.filter((s) => s !== item);
        return new Response(null, { status: 204 });
      }
    }
    if (path === "/api/v1/notification-preferences") {
      if (method === "PUT") store.preferences = body.event_types;
      return json({ event_types: store.preferences });
    }
    if (path === "/api/v1/notification-preferences/time-windows") {
      if (method === "PUT") store.timeWindows = body.time_windows;
      return json({ time_windows: store.timeWindows });
    }
    if (path === "/api/v1/notifications/unread-count") {
      return json({ unread: store.unread });
    }
    if (path === "/api/v1/notifications/read" && method === "POST") {
      store.unread = 0;
      return json({ unread: store.unread });
    }
    if (path === "/api/v1/notifications") {
      const page = server.pages?.[url.searchParams.get("cursor") ?? ""];
      return json(page ?? { items: [], next_cursor: null });
    }
    return errorResponse("NOT_FOUND", 404);
  });
  return Object.assign(fetchMock, { store });
}

export type NotificationFetch = ReturnType<typeof notificationFetch>;

/** Notification calls made so far, with their method, headers and body. */
export function notificationCalls(fetchMock: NotificationFetch, pathname?: string) {
  return fetchMock.mock.calls
    .map(([input, init]) => ({
      url: new URL(String(input)),
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    }))
    .filter(({ url }) => url.host === "notification" && url.pathname.startsWith("/api/v1/"))
    .filter(({ url }) => !pathname || url.pathname.startsWith(pathname));
}

/** Renders the app at `path`, signed in with `token` when given, at the fixtures' clock or `nowSeconds`. */
export function renderAt(
  path: string,
  fetchMock: NotificationFetch,
  token?: string,
  nowSeconds: () => number = clock
) {
  if (token) {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
  }
  window.history.pushState({}, "", path);
  const clients = createServiceClients({
    coreBaseUrl: "http://core",
    ticketingBaseUrl: "http://ticketing",
    notificationBaseUrl: "http://notification",
    fetchImpl: fetchMock as unknown as typeof fetch,
  });
  return render(
    <I18nProvider>
      <App clients={clients} nowSeconds={nowSeconds} />
    </I18nProvider>
  );
}
