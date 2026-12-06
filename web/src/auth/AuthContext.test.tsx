import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "../api/client";
import { CoreAccountsClient } from "../api/coreAccounts";
import {
  AuthProvider,
  SESSION_STORAGE_KEY,
  decodeJwtClaims,
  useAuth,
} from "./AuthContext";

function makeJwt(payload: Record<string, unknown>): string {
  const encode = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${encode({ alg: "RS256", typ: "JWT" })}.${encode(payload)}.signature`;
}

describe("AuthContext and JWT role decoding", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_acc_04_jwt_role_decoding", () => {
    const futureExp = Math.floor(Date.now() / 1000) + 1800;
    const passengerJwt = makeJwt({
      sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
      role: "passenger",
      exp: futureExp,
    });
    const staffJwt = makeJwt({
      sub: "11111111-1111-1111-1111-111111111111",
      role: "staff",
      exp: futureExp,
    });
    const expiredJwt = makeJwt({
      sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
      role: "staff",
      exp: Math.floor(Date.now() / 1000) - 10,
    });

    expect(decodeJwtClaims(passengerJwt)?.role).toBe("passenger");
    expect(decodeJwtClaims(staffJwt)?.role).toBe("staff");
    expect(decodeJwtClaims(expiredJwt)).toBeNull();
    expect(decodeJwtClaims("invalid-token")).toBeNull();
  });

  it("test_fr_acc_02_session_storage_and_sign_out", async () => {
    const futureExp = Math.floor(Date.now() / 1000) + 1800;
    const token = makeJwt({
      sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
      role: "passenger",
      exp: futureExp,
    });

    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      if (String(url).endsWith("/api/v1/sessions")) {
        return new Response(
          JSON.stringify({ access_token: token, token_type: "Bearer", expires_in: 1800 }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
          email: "ana@example.org",
          display_name: "Ana",
          role: "passenger",
          created_at: "2026-11-01T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const accountsClient = new CoreAccountsClient(
      new BackendClient({
        baseUrl: "http://core.local",
        fetchImpl: fetchMock as unknown as typeof fetch,
      })
    );

    const { result } = renderHook(() => useAuth(), {
      wrapper: ({ children }) => (
        <AuthProvider accountsClient={accountsClient}>{children}</AuthProvider>
      ),
    });

    await act(async () => {
      await result.current.signIn({ email: "ana@example.org", password: "correct-horse-battery" });
    });

    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(token);
    await waitFor(() => {
      expect(result.current.account?.email).toBe("ana@example.org");
    });

    act(() => {
      result.current.signOut();
    });

    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    expect(result.current.token).toBeNull();
    expect(result.current.account).toBeNull();
  });
});
