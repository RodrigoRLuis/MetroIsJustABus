import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "../api/client";
import { CoreAccountsClient } from "../api/coreAccounts";
import { AuthProvider, SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { AccountPage } from "./AccountPage";

function makeJwt(role: "passenger" | "staff"): string {
  const encode = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const exp = Math.floor(Date.now() / 1000) + 1800;
  return `${encode({ alg: "RS256", typ: "JWT" })}.${encode({
    sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
    role,
    exp,
  })}.signature`;
}

function renderAccountPage(fetchImpl: typeof fetch) {
  const accountsClient = new CoreAccountsClient(
    new BackendClient({ baseUrl: "http://core.local", fetchImpl })
  );
  return render(
    <I18nProvider>
      <AuthProvider accountsClient={accountsClient}>
        <AccountPage />
      </AuthProvider>
    </I18nProvider>
  );
}

describe("AccountPage flows", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_acc_01_signup_and_duplicate_email", async () => {
    let attempt = 0;
    const fetchMock = vi.fn(async () => {
      attempt += 1;
      if (attempt === 1) {
        return new Response(
          JSON.stringify({
            error: {
              code: "EMAIL_ALREADY_REGISTERED",
              message: "An account with this email exists.",
              correlation_id: "cid-dup-1",
            },
          }),
          { status: 409, headers: { "Content-Type": "application/json" } }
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
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    });

    renderAccountPage(fetchMock as unknown as typeof fetch);

    fireEvent.click(screen.getByRole("tab", { name: "Create account" }));
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: "ana@example.org" } });
    fireEvent.change(screen.getByLabelText(/Display name/i), { target: { value: "Ana" } });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("cid-dup-1");

    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Account created/i);
  });

  it("test_fr_acc_02_signin_signout_and_invalid_credentials", async () => {
    const token = makeJwt("passenger");
    let loginAttempt = 0;
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      if (String(url).endsWith("/api/v1/sessions")) {
        loginAttempt += 1;
        if (loginAttempt === 1) {
          return new Response(
            JSON.stringify({
              error: {
                code: "INVALID_CREDENTIALS",
                message: "Bad credentials",
                correlation_id: "cid-bad-1",
              },
            }),
            { status: 401, headers: { "Content-Type": "application/json" } }
          );
        }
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

    renderAccountPage(fetchMock as unknown as typeof fetch);

    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: "ana@example.org" } });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: "wrong-pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("cid-bad-1");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();

    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Your Profile" })).toBeInTheDocument();
    expect(screen.getByText("ana@example.org")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
  });

  it("test_fr_acc_03_profile_update", async () => {
    const token = makeJwt("passenger");
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);

    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        return new Response(
          JSON.stringify({
            account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
            email: "ana@example.org",
            display_name: "Ana Sousa",
            role: "passenger",
            created_at: "2026-11-01T10:00:00Z",
          }),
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

    renderAccountPage(fetchMock as unknown as typeof fetch);

    const input = await screen.findByLabelText("Display name");
    fireEvent.change(input, { target: { value: "Ana Sousa" } });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Profile updated.");
    expect(screen.getByText("Ana Sousa")).toBeInTheDocument();
  });

  it("test_fr_acc_05_account_deletion", async () => {
    const token = makeJwt("passenger");
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);

    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        return new Response(null, { status: 204 });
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

    renderAccountPage(fetchMock as unknown as typeof fetch);

    await screen.findByRole("heading", { name: "Your Profile" });
    fireEvent.click(screen.getByRole("button", { name: "Delete my account" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    await waitFor(() => {
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
      expect(screen.getByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
    });
  });
});
