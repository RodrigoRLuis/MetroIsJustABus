import { afterEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "./client";
import { CoreAdminClient } from "./coreAdmin";

const STOP_ID = "738985b6-f41c-4484-8e96-2bc80d79c5bf";
const LINE_ID = "a5b13220-b950-4065-9009-2f59b6881e59";
const SCHEDULE_ID = "b9be73fe-1927-4c26-b743-56d3b00fa720";
const TRIP_ID = "5703a225-fc60-4845-a289-0cd028558b74";

function clientWith(fetchMock: ReturnType<typeof vi.fn>) {
  return new CoreAdminClient(
    new BackendClient({ baseUrl: "http://core", fetchImpl: fetchMock as unknown as typeof fetch })
  );
}

describe("CoreAdminClient", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("test_fr_net_01_admin_client_sends_staff_token_and_bodies", async () => {
    const fetchMock = vi.fn(
      async (_url: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ items: [] }), { status: 200 })
    );
    const admin = clientWith(fetchMock);
    const stops = [
      { stop_id: STOP_ID, travel_minutes: 0 },
      { stop_id: "ac755c98-3dba-4d79-ac7a-3a286d0e8c24", travel_minutes: 4 },
    ];
    const schedule = {
      line_id: LINE_ID,
      name: "Weekdays",
      days_of_week: [1, 2, 3, 4, 5],
      valid_from: "2026-12-01",
      valid_to: "2026-12-31",
      priority: 0,
      trips: [{ departure: "07:15", capacity: 80 }],
    };

    await admin.listStops("jwt-staff");
    await admin.createStop("jwt-staff", { name: "Praça do Comércio", latitude: 38.7, longitude: -9.1 });
    await admin.updateStop("jwt-staff", STOP_ID, { name: "Comércio" });
    await admin.deactivateStop("jwt-staff", STOP_ID);
    await admin.listLines("jwt-staff");
    await admin.createLine("jwt-staff", { code: "3", name: "Line 3", stops });
    await admin.updateLine("jwt-staff", LINE_ID, { name: "Line 3", stops });
    await admin.deactivateLine("jwt-staff", LINE_ID);
    await admin.listSchedules("jwt-staff", LINE_ID);
    await admin.getSchedule("jwt-staff", SCHEDULE_ID);
    await admin.createSchedule("jwt-staff", schedule);
    await admin.publishSchedule("jwt-staff", SCHEDULE_ID);
    await admin.withdrawSchedule("jwt-staff", SCHEDULE_ID);
    await admin.overrideCapacity("jwt-staff", TRIP_ID, 100);

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      request: `${init?.method} ${String(url)}`,
      auth: (init?.headers as Record<string, string>).Authorization,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    }));
    expect(calls.map((c) => c.request)).toEqual([
      "GET http://core/api/v1/admin/stops",
      "POST http://core/api/v1/admin/stops",
      `PATCH http://core/api/v1/admin/stops/${STOP_ID}`,
      `POST http://core/api/v1/admin/stops/${STOP_ID}/deactivation`,
      "GET http://core/api/v1/admin/lines",
      "POST http://core/api/v1/admin/lines",
      `PATCH http://core/api/v1/admin/lines/${LINE_ID}`,
      `POST http://core/api/v1/admin/lines/${LINE_ID}/deactivation`,
      `GET http://core/api/v1/admin/schedules?line_id=${LINE_ID}`,
      `GET http://core/api/v1/admin/schedules/${SCHEDULE_ID}`,
      "POST http://core/api/v1/admin/schedules",
      `POST http://core/api/v1/admin/schedules/${SCHEDULE_ID}/publication`,
      `POST http://core/api/v1/admin/schedules/${SCHEDULE_ID}/withdrawal`,
      `PUT http://core/api/v1/admin/trips/${TRIP_ID}/capacity`,
    ]);
    expect(calls.every((c) => c.auth === "Bearer jwt-staff")).toBe(true);
    expect(calls[1].body).toEqual({ name: "Praça do Comércio", latitude: 38.7, longitude: -9.1 });
    expect(calls[2].body).toEqual({ name: "Comércio" });
    expect(calls[5].body).toEqual({ code: "3", name: "Line 3", stops });
    // A line's code is fixed at creation, so an update never sends one (TD-011).
    expect(calls[6].body).toEqual({ name: "Line 3", stops });
    expect(calls[10].body).toEqual(schedule);
    expect(calls[13].body).toEqual({ capacity: 100 });
  });

  it("test_nfr_com_05_staff_write_times_out_after_10_s_without_retry", async () => {
    vi.useFakeTimers();
    // Never answers until the client aborts.
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const admin = clientWith(fetchMock);

    const result = admin.publishSchedule("jwt-staff", SCHEDULE_ID).catch((error: unknown) => error);
    // TD-002: a publication may write 90 days of trips, so a write waits 10 s.
    await vi.advanceTimersByTimeAsync(9999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(10_000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_fr_dis_01_admin_client_sends_disruption_bodies_and_key", async () => {
    const fetchMock = vi.fn(
      async (_url: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ items: [], next_cursor: null }), { status: 200 })
    );
    const admin = clientWith(fetchMock);
    const DISRUPTION_ID = "734f6f30-64e5-4813-9e6e-2484779f4963";
    const input = {
      type: "cancellation" as const,
      description: "Line 3 cancelled",
      starts_at: "2026-12-08T06:00:00Z",
      ends_at: null,
      line_ids: [LINE_ID],
    };

    await admin.listDisruptions("jwt-staff", { status: "resolved", lineId: LINE_ID }, "cursor-2");
    await admin.getDisruption("jwt-staff", DISRUPTION_ID);
    await admin.previewDisruption("jwt-staff", input);
    await admin.registerDisruption("jwt-staff", input, "key-1");
    await admin.updateDisruption("jwt-staff", DISRUPTION_ID, { ends_at: "2026-12-08T22:00:00Z" });
    await admin.resolveDisruption("jwt-staff", DISRUPTION_ID);
    await admin.withdrawDisruption("jwt-staff", DISRUPTION_ID);

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      request: `${init?.method} ${String(url)}`,
      headers: init?.headers as Record<string, string>,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    }));
    expect(calls.map((c) => c.request)).toEqual([
      `GET http://core/api/v1/admin/disruptions?status=resolved&line_id=${LINE_ID}&cursor=cursor-2`,
      `GET http://core/api/v1/admin/disruptions/${DISRUPTION_ID}`,
      "POST http://core/api/v1/admin/disruptions/preview",
      "POST http://core/api/v1/admin/disruptions",
      `PATCH http://core/api/v1/admin/disruptions/${DISRUPTION_ID}`,
      `POST http://core/api/v1/admin/disruptions/${DISRUPTION_ID}/resolution`,
      `POST http://core/api/v1/admin/disruptions/${DISRUPTION_ID}/withdrawal`,
    ]);
    expect(calls.every((c) => c.headers.Authorization === "Bearer jwt-staff")).toBe(true);
    expect(calls[2].body).toEqual(input);
    expect(calls[3].body).toEqual(input);
    // TD-002: the registration carries the draft's key, so sending it again registers once.
    expect(calls[3].headers["Idempotency-Key"]).toBe("key-1");
    expect(calls[2].headers["Idempotency-Key"]).toBeUndefined();
    expect(calls[4].body).toEqual({ ends_at: "2026-12-08T22:00:00Z" });
  });

  it("test_fr_acc_04_staff_account_client_calls", async () => {
    const account = {
      account_id: "3c6e9f2a-4b7d-4e1a-9c8f-5d2b7a0e3f61",
      email: "rui@example.org",
      display_name: "Rui",
      role: "staff",
      created_at: "2026-12-10T09:00:00Z",
    };
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(JSON.stringify(account), { status: 201 })
        : new Response(JSON.stringify({ items: [account] }), { status: 200 })
    );
    const admin = clientWith(fetchMock);
    const input = { email: "rui@example.org", password: "correct-horse-battery", display_name: "Rui" };

    expect(await admin.listStaffAccounts("jwt-staff")).toEqual([account]);
    expect(await admin.createStaffAccount("jwt-staff", input)).toEqual(account);

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      request: `${init?.method} ${String(url)}`,
      headers: init?.headers as Record<string, string>,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    }));
    expect(calls.map((c) => c.request)).toEqual([
      "GET http://core/api/v1/admin/accounts?role=staff",
      "POST http://core/api/v1/admin/accounts",
    ]);
    expect(calls.every((c) => c.headers.Authorization === "Bearer jwt-staff")).toBe(true);
    // The contract takes exactly these three fields and no role (TD-001 of add-staff-account-creation).
    expect(calls[1].body).toEqual(input);
    expect(calls[1].headers["Idempotency-Key"]).toBeUndefined();
  });

  it("test_nfr_com_05_staff_account_creation_sent_once_with_10_s_timeout", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const admin = clientWith(fetchMock);

    const result = admin
      .createStaffAccount("jwt-staff", { email: "rui@example.org", password: "x".repeat(12), display_name: "Rui" })
      .catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(9999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(10_000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
