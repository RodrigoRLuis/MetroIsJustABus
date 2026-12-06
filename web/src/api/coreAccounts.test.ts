import { describe, expect, it, vi } from "vitest";
import { BackendClient } from "./client";
import { CoreAccountsClient } from "./coreAccounts";

describe("CoreAccountsClient", () => {
  it("test_fr_acc_01_register_and_login_api_calls", async () => {
    const calls: Array<{ url: string; method?: string; auth?: string; body?: string }> = [];
    const fetchMock = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      calls.push({
        url: String(url),
        method: init?.method,
        auth: headers.Authorization,
        body: init?.body ? String(init.body) : undefined,
      });

      if (String(url).endsWith("/api/v1/accounts")) {
        return new Response(
          JSON.stringify({
            account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
            email: "ana@example.org",
            display_name: "Ana",
            role: "passenger",
            created_at: "2026-11-01T10:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        );
      }

      if (String(url).endsWith("/api/v1/sessions")) {
        return new Response(
          JSON.stringify({
            access_token: "token-abc",
            token_type: "Bearer",
            expires_in: 1800,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }

      return new Response(null, { status: 204 });
    });

    const accounts = new CoreAccountsClient(
      new BackendClient({
        baseUrl: "http://core.local",
        fetchImpl: fetchMock as unknown as typeof fetch,
      })
    );

    const created = await accounts.registerAccount({
      email: "ana@example.org",
      password: "correct-horse-battery",
      display_name: "Ana",
    });
    expect(created.email).toBe("ana@example.org");
    expect(created.role).toBe("passenger");

    const session = await accounts.createSession({
      email: "ana@example.org",
      password: "correct-horse-battery",
    });
    expect(session.access_token).toBe("token-abc");

    await accounts.deleteOwnAccount("token-abc");
    expect(calls[0]).toMatchObject({ url: "http://core.local/api/v1/accounts", method: "POST" });
    expect(calls[1]).toMatchObject({ url: "http://core.local/api/v1/sessions", method: "POST" });
    expect(calls[2]).toMatchObject({
      url: "http://core.local/api/v1/accounts/me",
      method: "DELETE",
      auth: "Bearer token-abc",
    });
  });
});
