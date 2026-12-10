import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "../api/client";
import { CoreAccountsClient } from "../api/coreAccounts";
import { AuthProvider, SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { AccountPage } from "./AccountPage";

// Fixed clock (config.yaml: no real clocks in tests); tokens expire 30 minutes after it.
const NOW = Date.UTC(2026, 11, 1, 12, 0, 0) / 1000;
const clock = () => NOW;

function makeJwt(role: "passenger" | "staff"): string {
  const encode = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const exp = NOW + 1800;
  return `${encode({ alg: "RS256", typ: "JWT" })}.${encode({
    sub: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
    role,
    exp,
  })}.signature`;
}

const ACCOUNT = {
  account_id: "97da7ee2-ffc0-4e18-b65d-16c688d4609e",
  email: "ana@example.org",
  display_name: "Ana",
  role: "passenger",
  created_at: "2026-11-01T10:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function errorResponse(status: number, code: string, correlationId: string): Response {
  return jsonResponse({ error: { code, message: code, correlation_id: correlationId } }, status);
}

function renderAccountPage(fetchImpl: typeof fetch) {
  const accountsClient = new CoreAccountsClient(
    new BackendClient({ baseUrl: "http://core.local", fetchImpl })
  );
  return render(
    <I18nProvider>
      <AuthProvider accountsClient={accountsClient} nowSeconds={clock}>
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
    // The profile loads after the token is stored, so wait for it rather than racing the fetch.
    expect(await screen.findByText("ana@example.org")).toBeInTheDocument();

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

    // Each button sits to the right of what it acts on (redesign-web-shell TD-015): Save profile beside the
    // name, Delete my account beside its explanation, Sign out at the right of the card.
    const deleteButton = await screen.findByRole("button", { name: "Delete my account" });
    const save = screen.getByRole("button", { name: "Save profile" });
    expect(save.parentElement).toHaveClass("inline-form");
    expect(save.previousElementSibling).toContainElement(screen.getByRole("textbox", { name: "Display name" }));
    expect(deleteButton.parentElement).toHaveClass("split-row");
    expect(deleteButton.previousElementSibling?.tagName).toBe("P");
    expect(screen.getByRole("button", { name: "Sign out" }).parentElement).toHaveClass("btn-row", "btn-row--end");

    fireEvent.click(deleteButton);
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    await waitFor(() => {
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
      expect(screen.getByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
    });
  });

  it("test_fr_acc_02_signin_dependency_unavailable_stores_no_token", async () => {
    const fetchMock = vi.fn(async () =>
      errorResponse(503, "DEPENDENCY_UNAVAILABLE", "cid-down-1")
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: "ana@example.org" } });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("temporarily unavailable");
    expect(alert).toHaveTextContent("cid-down-1");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    // POST /sessions is never retried (NFR-COM-06).
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_fr_acc_03_expired_token_clears_session", async () => {
    // GET /accounts/me rejects the stored token.
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    const getRejected = vi.fn(async () =>
      errorResponse(401, "AUTHENTICATION_REQUIRED", "cid-401-get")
    );
    const first = renderAccountPage(getRejected as unknown as typeof fetch);

    expect(await screen.findByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/session has expired/i);
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    first.unmount();

    // PATCH /accounts/me rejects the token after the profile loaded.
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    const patchRejected = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      init?.method === "PATCH"
        ? errorResponse(401, "AUTHENTICATION_REQUIRED", "cid-401-patch")
        : jsonResponse(ACCOUNT)
    );
    renderAccountPage(patchRejected as unknown as typeof fetch);

    const input = await screen.findByLabelText("Display name");
    fireEvent.change(input, { target: { value: "Ana Sousa" } });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));

    expect(await screen.findByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
    expect(screen.getByText(/session has expired/i)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });

  it("test_nfr_avl_03_profile_load_failure_shows_retry_and_sign_out", async () => {
    const token = makeJwt("passenger");
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
    let coreUp = false;
    const fetchMock = vi.fn(async () =>
      coreUp ? jsonResponse(ACCOUNT) : errorResponse(503, "DEPENDENCY_UNAVAILABLE", "cid-load-1")
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("temporarily unavailable");
    expect(alert).toHaveTextContent("cid-load-1");
    // One consultation retry, then the failure is shown instead of a blank page.
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(token);
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    coreUp = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("ana@example.org")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("test_fr_acc_03_created_at_shown_in_lisbon_time", async () => {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    // 23:30 UTC on 31 July is 00:30 on 1 August in Lisbon (WEST, UTC+1).
    const fetchMock = vi.fn(async () =>
      jsonResponse({ ...ACCOUNT, created_at: "2026-07-31T23:30:00Z" })
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    const shown = await screen.findByText("1 August 2026");
    expect(shown).toHaveAttribute("datetime", "2026-07-31T23:30:00Z");
  });

  it("test_fr_acc_05_delete_expired_token_clears_session", async () => {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("passenger"));
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      init?.method === "DELETE"
        ? errorResponse(401, "AUTHENTICATION_REQUIRED", "cid-401-del")
        : jsonResponse(ACCOUNT)
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    await screen.findByText("ana@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Delete my account" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    expect(await screen.findByRole("heading", { name: "Passenger Account" })).toBeInTheDocument();
    expect(screen.getByText(/session has expired/i)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });

  it("test_fr_acc_05_delete_dependency_unavailable_keeps_session", async () => {
    const token = makeJwt("passenger");
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      init?.method === "DELETE"
        ? errorResponse(503, "DEPENDENCY_UNAVAILABLE", "cid-del-down")
        : jsonResponse(ACCOUNT)
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    await screen.findByText("ana@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Delete my account" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("temporarily unavailable");
    expect(alert).toHaveTextContent("cid-del-down");
    const deletes = fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE");
    // DELETE is never auto-retried (NFR-COM-06).
    expect(deletes).toHaveLength(1);
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(token);
    expect(screen.getByText("ana@example.org")).toBeInTheDocument();
  });

  it("test_fr_acc_05_staff_profile_offers_no_account_deletion", async () => {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt("staff"));
    const fetchMock = vi.fn(async () =>
      jsonResponse({ ...ACCOUNT, email: "staff@example.org", role: "staff" })
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    expect(await screen.findByText("staff@example.org")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete my account" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });
});
