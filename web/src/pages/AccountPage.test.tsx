import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

function renderAccountPage(fetchImpl: typeof fetch, locale: "en" | "pt" = "en") {
  const accountsClient = new CoreAccountsClient(
    new BackendClient({ baseUrl: "http://core.local", fetchImpl })
  );
  return render(
    <I18nProvider initialLocale={locale}>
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
    // The sign-up label also holds the length hint; the show button and the repeat field start otherwise.
    fireEvent.change(screen.getByLabelText(/^Password/), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.change(screen.getByLabelText("Repeat the password"), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("cid-dup-1");

    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Account created/i);
  });

  it("test_fr_acc_01_signup_password_typed_twice", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(ACCOUNT, 201));
    renderAccountPage(fetchMock as unknown as typeof fetch);

    // Sign in: the password field has its show button.
    expect(screen.getByRole("button", { name: "Show password" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Create account" }));
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: "ana@example.org" } });
    fireEvent.change(screen.getByLabelText(/Display name/i), { target: { value: "Ana" } });
    fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "correct-horse-battery" } });
    fireEvent.change(screen.getByLabelText("Repeat the password"), { target: { value: "correct-horse-batery" } });
    // One show button, in the password field; the repeat field has none (redesign-web-shell TD-018).
    const toggle = screen.getByRole("button", { name: "Show password" });
    expect(screen.getByLabelText(/^Password/).parentElement).toContainElement(toggle);
    expect(screen.getByLabelText("Repeat the password")).toHaveAttribute("type", "password");

    // Different: nothing is sent, and both fields keep their text.
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByRole("alert")).toHaveTextContent("The two passwords are different.");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Repeat the password")).toHaveValue("correct-horse-batery");

    fireEvent.change(screen.getByLabelText("Repeat the password"), { target: { value: "correct-horse-battery" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Account created/i);
    expect(fetchMock).toHaveBeenCalledTimes(1);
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
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("cid-bad-1");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();

    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "correct-horse-battery" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Your Profile" })).toBeInTheDocument();
    // The profile loads after the token is stored, so wait for it rather than racing the fetch.
    expect(await screen.findByText("ana@example.org")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Account" })).toBeInTheDocument();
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
    fireEvent.click(screen.getByRole("button", { name: "Save new name" }));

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

    // Each button sits to the right (redesign-web-shell TD-015): Save new name under the centred name field, in its
    // "Change name" section; Save new password under its fields; Delete my account beside its explanation; Sign out at
    // the right of the card.
    const deleteButton = await screen.findByRole("button", { name: "Delete my account" });
    const save = screen.getByRole("button", { name: "Save new name" });
    expect(save.parentElement).toHaveClass("btn-row", "btn-row--end");
    expect(save.parentElement?.previousElementSibling).toContainElement(
      screen.getByRole("textbox", { name: "Display name" })
    );
    expect(save.closest("form")).toHaveClass("form-stack", "form-stack--centred");
    // The details above sit in the same centred column.
    expect(screen.getByText("Member since").closest("dl")).toHaveClass("profile-list--centred");
    expect(screen.getByRole("region", { name: "Change name" })).toContainElement(save);
    const changePassword = screen.getByRole("button", { name: "Save new password" });
    expect(changePassword.parentElement).toHaveClass("btn-row", "btn-row--end");
    expect(changePassword.closest("form")).toHaveClass("form-stack--centred");
    expect(deleteButton.parentElement).toHaveClass("split-row");
    expect(deleteButton.previousElementSibling?.tagName).toBe("P");
    expect(screen.getByRole("button", { name: "Sign out" }).parentElement).toHaveClass("btn-row", "btn-row--end");

    fireEvent.click(deleteButton);
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    await waitFor(() => {
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
      expect(screen.getByRole("heading", { name: "Account" })).toBeInTheDocument();
    });
  });

  it("test_fr_acc_02_signin_dependency_unavailable_stores_no_token", async () => {
    const fetchMock = vi.fn(async () =>
      errorResponse(503, "DEPENDENCY_UNAVAILABLE", "cid-down-1")
    );

    renderAccountPage(fetchMock as unknown as typeof fetch);

    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: "ana@example.org" } });
    fireEvent.change(screen.getByLabelText("Password"), {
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

    expect(await screen.findByRole("heading", { name: "Account" })).toBeInTheDocument();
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
    fireEvent.click(screen.getByRole("button", { name: "Save new name" }));

    expect(await screen.findByRole("heading", { name: "Account" })).toBeInTheDocument();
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

    expect(await screen.findByRole("heading", { name: "Account" })).toBeInTheDocument();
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

  describe("Change password", () => {
    const CURRENT = "old-password-1";
    const NEXT = "new-password-22";
    const isPasswordChange = (url: RequestInfo | URL, init?: RequestInit) =>
      String(url).endsWith("/api/v1/accounts/me/password") && init?.method === "POST";

    /** Signs in with a stored token and answers the password change with `answer`, the profile read with `account`. */
    function renderSignedIn(
      answer: () => Response | Promise<Response>,
      { role = "passenger" as "passenger" | "staff", locale = "en" as "en" | "pt" } = {}
    ) {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, makeJwt(role));
      const fetchMock = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) =>
        isPasswordChange(url, init) ? answer() : jsonResponse({ ...ACCOUNT, role })
      );
      renderAccountPage(fetchMock as unknown as typeof fetch, locale);
      const changes = () => fetchMock.mock.calls.filter(([url, init]) => isPasswordChange(url, init));
      return { fetchMock, changes };
    }

    const field = (name: string | RegExp) => screen.getByLabelText(name) as HTMLInputElement;

    async function fill(current: string, next: string, confirmation = next) {
      fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: current } });
      fireEvent.change(field(/^New password/), { target: { value: next } });
      fireEvent.change(field("Confirm new password"), { target: { value: confirmation } });
      fireEvent.click(screen.getByRole("button", { name: "Save new password" }));
    }

    const section = () => screen.getByRole("region", { name: "Change password" });

    function expectFieldsEmpty() {
      expect(field("Current password").value).toBe("");
      expect(field(/^New password/).value).toBe("");
      expect(field("Confirm new password").value).toBe("");
    }

    it("test_fr_acc_03_passenger_changes_password", async () => {
      const { changes } = renderSignedIn(() => new Response(null, { status: 204 }));
      await fill(CURRENT, NEXT);

      expect(await within(section()).findByRole("status")).toHaveTextContent(
        "Password changed. Use the new password the next time you sign in."
      );
      expect(changes()).toHaveLength(1);
      const [, init] = changes()[0];
      expect(JSON.parse(String(init?.body))).toEqual({ current_password: CURRENT, new_password: NEXT });
      expect((init?.headers as Record<string, string>).Authorization).toBe(`Bearer ${makeJwt("passenger")}`);
      expectFieldsEmpty();
      // The session stays: core keeps the token valid (ADR-005).
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(makeJwt("passenger"));
      expect(screen.getByRole("heading", { name: "Your Profile" })).toBeInTheDocument();
    });

    it("test_nfr_usa_01_show_password_on_current_and_new_only", async () => {
      renderSignedIn(() => new Response(null, { status: 204 }));
      await screen.findByLabelText("Current password");
      // A show button inside the current and new fields, none in the confirmation (redesign-web-shell TD-018).
      const toggles = within(section()).getAllByRole("button", { name: "Show password" });
      expect(toggles).toHaveLength(2);
      expect(field("Current password").parentElement).toContainElement(toggles[0]);
      expect(field(/^New password/).parentElement).toContainElement(toggles[1]);
      expect(field("Confirm new password").parentElement).not.toContainElement(toggles[0]);

      fireEvent.change(field("Current password"), { target: { value: CURRENT } });
      expect(toggles[0]).toHaveAttribute("aria-pressed", "false");
      fireEvent.click(toggles[0]);
      expect(field("Current password")).toHaveAttribute("type", "text");
      expect(field("Current password").value).toBe(CURRENT);
      expect(toggles[0]).toHaveAttribute("aria-pressed", "true");
      expect(field(/^New password/)).toHaveAttribute("type", "password");
      fireEvent.click(toggles[0]);
      expect(field("Current password")).toHaveAttribute("type", "password");
    });

    it("test_fr_acc_02_staff_changes_password", async () => {
      const { changes } = renderSignedIn(() => new Response(null, { status: 204 }), { role: "staff" });
      await fill(CURRENT, NEXT);

      expect(await within(section()).findByRole("status")).toHaveTextContent("Password changed.");
      const [, init] = changes()[0];
      expect((init?.headers as Record<string, string>).Authorization).toBe(`Bearer ${makeJwt("staff")}`);
    });

    it("test_nfr_sec_08_password_rules_checked_before_sending", async () => {
      const { changes } = renderSignedIn(() => new Response(null, { status: 204 }));
      const cases: Array<[string, string, string, string]> = [
        ["11 characters", "a".repeat(11), "a".repeat(11), "between 12 and 200 characters"],
        ["201 characters", "a".repeat(201), "a".repeat(201), "between 12 and 200 characters"],
        // 6 characters that are 12 UTF-16 units: the contract counts characters.
        ["6 emoji", "😀".repeat(6), "😀".repeat(6), "between 12 and 200 characters"],
        ["mismatch", NEXT, `${NEXT}x`, "does not match the new password"],
        ["same as current", CURRENT, CURRENT, "must be different from the current one"],
      ];
      for (const [label, next, confirmation, message] of cases) {
        await fill(CURRENT, next, confirmation);
        expect(within(section()).getByRole("alert"), label).toHaveTextContent(message);
        // Nothing was sent, so the fields stay for the person to fix.
        expect(field(/^New password/).value, label).toBe(next);
        expect(field("Current password").value, label).toBe(CURRENT);
      }
      expect(changes()).toHaveLength(0);

      // 200 characters is accepted.
      await fill(CURRENT, "b".repeat(200));
      expect(await within(section()).findByRole("status")).toHaveTextContent("Password changed.");
      expect(changes()).toHaveLength(1);
    });

    it("test_fr_acc_03_signed_out_sees_no_password_form", () => {
      renderAccountPage(vi.fn() as unknown as typeof fetch);
      expect(screen.getByRole("heading", { name: "Account" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Change password" })).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
    });

    it("test_fr_acc_03_wrong_current_password_keeps_the_new_one", async () => {
      const answers = [
        () => errorResponse(422, "CURRENT_PASSWORD_INCORRECT", "cid-wrong"),
        () => errorResponse(422, "PASSWORD_UNCHANGED", "cid-same"),
      ];
      let call = 0;
      const { changes } = renderSignedIn(() => answers[call++]());

      await fill("wrong-password", NEXT);
      expect(await within(section()).findByRole("alert")).toHaveTextContent(
        "The current password is wrong. Nothing was changed. (Correlation ID: cid-wrong)"
      );
      // Only the wrong field is cleared: the new password and its confirmation stay to be sent again.
      await waitFor(() => expect(field("Current password").value).toBe(""));
      expect(field(/^New password/).value).toBe(NEXT);
      expect(field("Confirm new password").value).toBe(NEXT);

      // A client that skipped the local rule still reads core's answer.
      await fill(CURRENT, NEXT);
      await waitFor(() =>
        expect(within(section()).getByRole("alert")).toHaveTextContent(
          "must be different from the current one. (Correlation ID: cid-same)"
        )
      );
      expectFieldsEmpty();
      expect(changes()).toHaveLength(2);
      // A 422 never ends the session.
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).not.toBeNull();
    });

    it("test_nfr_com_05_password_change_unknown_outcome_not_resent", async () => {
      const answers = [
        () => errorResponse(503, "DEPENDENCY_UNAVAILABLE", "cid-down"),
        () => Promise.reject(new TypeError("Failed to fetch")),
        // What fetch raises when the client's 1 s timer aborts the request.
        () => Promise.reject(Object.assign(new Error("The operation was aborted."), { name: "AbortError" })),
        // nginx's own HTML pages when core crashed mid-request or did not answer in time.
        () => new Response("<html><body>502 Bad Gateway</body></html>", { status: 502, headers: { "Content-Type": "text/html" } }),
        () => new Response("<html><body>504 Gateway Time-out</body></html>", { status: 504, headers: { "Content-Type": "text/html" } }),
      ];
      let call = 0;
      const { changes } = renderSignedIn(() => answers[call++]());

      await fill(CURRENT, NEXT);
      expect(await within(section()).findByRole("alert")).toHaveTextContent(
        "may have gone through. Try again; if your current password is then refused, the new one is already in use. (Correlation ID: cid-down)"
      );
      expectFieldsEmpty();
      expect(changes()).toHaveLength(1);

      await fill(CURRENT, NEXT);
      await waitFor(() => expect(changes()).toHaveLength(2));
      await waitFor(() =>
        expect(within(section()).getByRole("alert")).toHaveTextContent("may have gone through")
      );
      expectFieldsEmpty();

      for (const sent of [3, 4, 5]) {
        await fill(CURRENT, NEXT);
        await waitFor(() => expect(changes()).toHaveLength(sent));
        await waitFor(() =>
          expect(within(section()).getByRole("alert")).toHaveTextContent("may have gone through")
        );
        expectFieldsEmpty();
      }
      // One request per submit, never an automatic resend.
      expect(changes()).toHaveLength(5);
    });

    it("test_nfr_sec_01_password_change_401_ends_session", async () => {
      renderSignedIn(() => errorResponse(401, "AUTHENTICATION_REQUIRED", "cid-401"));
      await fill(CURRENT, NEXT);

      expect(await screen.findByRole("heading", { name: "Account" })).toBeInTheDocument();
      expect(screen.getByText(/session has expired/i)).toBeInTheDocument();
      expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
      expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
      expect(document.body).not.toHaveTextContent(CURRENT);
    });

    it("test_nfr_usa_04_password_change_in_portuguese", async () => {
      renderSignedIn(() => errorResponse(422, "CURRENT_PASSWORD_INCORRECT", "cid-pt"), { locale: "pt" });
      const pt = screen.findByRole("region", { name: "Alterar palavra-passe" });
      const region = await pt;
      fireEvent.change(within(region).getByLabelText("Palavra-passe atual"), { target: { value: CURRENT } });
      fireEvent.change(within(region).getByLabelText(/^Nova palavra-passe/), { target: { value: "curta" } });
      fireEvent.change(within(region).getByLabelText("Confirmar nova palavra-passe"), { target: { value: "curta" } });
      fireEvent.click(within(region).getByRole("button", { name: "Guardar nova palavra-passe" }));
      expect(within(region).getByRole("alert")).toHaveTextContent("entre 12 e 200 caracteres");

      fireEvent.change(within(region).getByLabelText(/^Nova palavra-passe/), { target: { value: NEXT } });
      fireEvent.change(within(region).getByLabelText("Confirmar nova palavra-passe"), { target: { value: NEXT } });
      fireEvent.click(within(region).getByRole("button", { name: "Guardar nova palavra-passe" }));
      await waitFor(() =>
        expect(within(region).getByRole("alert")).toHaveTextContent(
          "A palavra-passe atual está errada. Nada foi alterado. (ID de correlação: cid-pt)"
        )
      );
    });
  });
});
