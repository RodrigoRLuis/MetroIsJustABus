import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, BackendClient } from "./client";
import { TicketingClient } from "./ticketing";
import { purchaseFailure } from "../tickets/purchase";

describe("TicketingClient", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("test_fr_tkt_03_purchase_sends_token_key_and_type_only", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify({ purchase_id: "p", ticket_id: "t" }), { status: 201 })
    );
    const ticketing = new TicketingClient(
      new BackendClient({ baseUrl: "http://ticketing", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    await expect(ticketing.purchase("jwt-1", "type-1", "key-1")).resolves.toEqual({
      purchase_id: "p",
      ticket_id: "t",
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://ticketing/api/v1/purchases");
    expect(init?.method).toBe("POST");
    const headers = init?.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer jwt-1");
    expect(headers["Idempotency-Key"]).toBe("key-1");
    expect(JSON.parse(String(init?.body))).toEqual({ ticket_type_id: "type-1" });
  });

  it("test_nfr_com_05_purchase_times_out_after_4_s_without_retry", async () => {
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
    const ticketing = new TicketingClient(
      new BackendClient({ baseUrl: "http://ticketing", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    const result = ticketing.purchase("jwt-1", "type-1", "key-1").catch((error: unknown) => error);
    // contracts/openapi/ticketing-v1.yaml: 4 s per attempt for the purchase.
    await vi.advanceTimersByTimeAsync(3999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_nfr_com_05_boarding_times_out_after_2_s_without_retry", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const ticketing = new TicketingClient(
      new BackendClient({ baseUrl: "http://ticketing", fetchImpl: fetchMock as unknown as typeof fetch })
    );
    const input = { ticket_id: "t", trip_id: "trip", stop_id: "s", validated_at: "2026-12-07T10:00:00Z" };

    const result = ticketing.validate("jwt-1", input, "key-1").catch((error: unknown) => error);
    // Design TD-002: 2 s, above ticketing's ~0.9 s trip backfill and the 1 s target.
    await vi.advanceTimersByTimeAsync(1999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://ticketing/api/v1/validations");
    expect((init?.headers as Record<string, string>)["Idempotency-Key"]).toBe("key-1");
    expect(JSON.parse(String(init?.body))).toEqual(input);
  });

  it("test_fr_tkt_05_purchase_failures_mapped_by_code", () => {
    const error = (code: string, status: number) => new ApiError(code, code, "", status);
    expect(purchaseFailure(error("PAYMENT_DECLINED", 422))).toBe("declined");
    expect(purchaseFailure(error("TICKET_TYPE_UNAVAILABLE", 422))).toBe("unavailable");
    expect(purchaseFailure(error("NOT_FOUND", 404))).toBe("unavailable");
    expect(purchaseFailure(error("AUTHENTICATION_REQUIRED", 401))).toBe("expired");
    expect(purchaseFailure(error("REQUEST_TIMEOUT", 0))).toBe("unconfirmed");
    expect(purchaseFailure(error("DEPENDENCY_UNAVAILABLE", 503))).toBe("unconfirmed");
    expect(purchaseFailure(error("HTTP_ERROR", 502))).toBe("unconfirmed");
    expect(purchaseFailure(error("HTTP_ERROR", 504))).toBe("unconfirmed");
    expect(purchaseFailure(error("IDEMPOTENCY_CONFLICT", 409))).toBe("failed");
    expect(purchaseFailure(error("INVALID_INPUT", 400))).toBe("failed");
    expect(purchaseFailure(error("FORBIDDEN", 403))).toBe("failed");
  });

  it("test_fr_occ_05_occupancy_and_types_are_public_reads", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      new Response("[]", { status: 200 })
    );
    const ticketing = new TicketingClient(
      new BackendClient({ baseUrl: "http://ticketing", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    await ticketing.listTicketTypes();
    await ticketing.getOccupancy("trip/1");
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
      "http://ticketing/api/v1/ticket-types",
      "http://ticketing/api/v1/trips/trip%2F1/occupancy",
    ]);
    for (const [, init] of fetchMock.mock.calls) {
      expect((init?.headers as Record<string, string>).Authorization).toBeUndefined();
    }
  });
});
