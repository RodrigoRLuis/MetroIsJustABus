import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, BackendClient } from "./client";
import { createServiceClients } from "./services";
import { useServiceHealth } from "./useServiceHealth";

describe("BackendClient and service health isolation", () => {
  it("test_nfr_avl_03_api_client_correlation_and_error_envelope", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      expect(headers["X-Correlation-Id"]).toBe("cid-123");

      return new Response(
        JSON.stringify({
          error: {
            code: "TICKET_EXPIRED",
            message: "Ticket expired",
            correlation_id: "cid-123",
          },
        }),
        {
          status: 422,
          headers: { "Content-Type": "application/json", "X-Correlation-Id": "cid-123" },
        }
      );
    });

    const client = new BackendClient({
      baseUrl: "http://core.local",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await expect(client.get("/api/v1/tickets/1", "cid-123")).rejects.toMatchObject({
      name: "ApiError",
      code: "TICKET_EXPIRED",
      correlationId: "cid-123",
      status: 422,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_nfr_avl_03_api_client_timeout_and_retry", async () => {
    let calls = 0;
    const fetchMock = vi.fn(async () => {
      calls += 1;
      if (calls === 1) {
        return new Response(
          JSON.stringify({
            error: {
              code: "DEPENDENCY_UNAVAILABLE",
              message: "temporarily unavailable",
              correlation_id: "cid-retry",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ status: "ready", component: "core" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const client = new BackendClient({
      baseUrl: "http://core.local",
      retryDelayMs: 0,
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const result = await client.get<{ status: string }>("/health", "cid-retry");
    expect(result.status).toBe("ready");
    expect(fetchMock).toHaveBeenCalledTimes(2);

    const timeoutFetch = vi.fn((_url: RequestInfo | URL, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });

    const slowClient = new BackendClient({
      baseUrl: "http://core.local",
      timeoutMs: 10,
      retryDelayMs: 0,
      fetchImpl: timeoutFetch as unknown as typeof fetch,
    });

    await expect(slowClient.get("/api/v1/lines", { timeoutMs: 10 })).rejects.toMatchObject({
      code: "REQUEST_TIMEOUT",
    });
    expect(timeoutFetch).toHaveBeenCalledTimes(2);

    timeoutFetch.mockClear();
    await expect(slowClient.post("/api/v1/tickets", { id: 1 })).rejects.toMatchObject({
      code: "REQUEST_TIMEOUT",
    });
    expect(timeoutFetch).toHaveBeenCalledTimes(1);
  });

  it("test_fr_acc_02_client_sends_bearer_token_and_handles_204", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      expect(headers.Authorization).toBe("Bearer jwt-token-1");
      if (init?.method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      return new Response(JSON.stringify({ display_name: "Ana Sousa" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const client = new BackendClient({
      baseUrl: "http://core.local",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const updated = await client.patch<{ display_name: string }>(
      "/api/v1/accounts/me",
      { display_name: "Ana Sousa" },
      { token: "jwt-token-1", timeoutMs: 1000 }
    );
    expect(updated.display_name).toBe("Ana Sousa");

    await expect(
      client.delete("/api/v1/accounts/me", { token: "jwt-token-1", timeoutMs: 1000 })
    ).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("test_nfr_avl_03_partial_backend_outage_isolates_failure", async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const target = String(url);
      if (target.startsWith("http://notification")) {
        return new Response(
          JSON.stringify({
            error: {
              code: "SERVICE_DOWN",
              message: "Notification down",
              correlation_id: "cid-notif-down",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        );
      }
      const component = target.startsWith("http://core") ? "core" : "ticketing";
      return new Response(JSON.stringify({ status: "ready", component }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const clients = createServiceClients({
      coreBaseUrl: "http://core",
      ticketingBaseUrl: "http://ticketing",
      notificationBaseUrl: "http://notification",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const { result } = renderHook(() => useServiceHealth(clients));

    await waitFor(() => {
      expect(result.current.health.core.status).toBe("ready");
      expect(result.current.health.ticketing.status).toBe("ready");
      expect(result.current.health.notification.status).toBe("degraded");
      expect(result.current.health.notification.errorCode).toBe("SERVICE_DOWN");
      expect(result.current.health.notification.correlationId).toBe("cid-notif-down");
    });
  });
});
