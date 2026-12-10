import { afterEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "./client";
import { CoreAccountsClient } from "./coreAccounts";

describe("CoreAccountsClient", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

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

  it("test_fr_acc_03_get_and_update_own_account_api_calls", async () => {
    const account = {
      account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
      email: "ana@example.org",
      display_name: "Ana",
      role: "passenger",
      created_at: "2026-11-01T10:00:00Z",
    };
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      return new Response(JSON.stringify({ ...account, ...body }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const accounts = new CoreAccountsClient(
      new BackendClient({
        baseUrl: "http://core.local",
        fetchImpl: fetchMock as unknown as typeof fetch,
      })
    );

    const loaded = await accounts.getOwnAccount("token-abc");
    expect(loaded.display_name).toBe("Ana");

    const updated = await accounts.updateOwnAccount("token-abc", { display_name: "Ana Sousa" });
    expect(updated.display_name).toBe("Ana Sousa");

    const [getCall, patchCall] = fetchMock.mock.calls;
    expect(String(getCall[0])).toBe("http://core.local/api/v1/accounts/me");
    expect(getCall[1]?.method).toBe("GET");
    expect((getCall[1]?.headers as Record<string, string>).Authorization).toBe("Bearer token-abc");
    expect(patchCall[1]?.method).toBe("PATCH");
    expect(JSON.parse(String(patchCall[1]?.body))).toEqual({ display_name: "Ana Sousa" });
    expect((patchCall[1]?.headers as Record<string, string>).Authorization).toBe("Bearer token-abc");
  });

  it("test_fr_acc_03_change_password_request_sent_once", async () => {
    const input = { current_password: "old-password-1", new_password: "new-password-22" };
    let answer: "204" | "503" | "hang" = "204";
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((resolve, reject) => {
          if (answer === "204") resolve(new Response(null, { status: 204 }));
          if (answer === "503") {
            resolve(
              new Response(
                JSON.stringify({ error: { code: "DEPENDENCY_UNAVAILABLE", message: "down", correlation_id: "cid-503" } }),
                { status: 503, headers: { "Content-Type": "application/json" } }
              )
            );
          }
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const accounts = new CoreAccountsClient(
      new BackendClient({ baseUrl: "http://core.local", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    // 204 resolves with no body.
    await expect(accounts.changeOwnPassword("token-abc", input)).resolves.toBeUndefined();
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://core.local/api/v1/accounts/me/password");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer token-abc");
    expect(JSON.parse(String(init?.body))).toEqual(input);

    // 503 is not retried (TD-002: a repeat after a committed change would be answered 422).
    answer = "503";
    await expect(accounts.changeOwnPassword("token-abc", input)).rejects.toMatchObject({
      code: "DEPENDENCY_UNAVAILABLE",
      status: 503,
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    // No answer: times out after 1 s, sent once. Fake timers only here: reading a JSON body needs real ones.
    vi.useFakeTimers();
    answer = "hang";
    const pending = accounts.changeOwnPassword("token-abc", input).catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(999);
    expect(fetchMock.mock.calls[2][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(await pending).toMatchObject({ code: "REQUEST_TIMEOUT" });
    await vi.advanceTimersByTimeAsync(2000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
