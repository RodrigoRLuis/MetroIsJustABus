import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import type { Account } from "../api/coreAccounts";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { en } from "../i18n/en";
import { pt } from "../i18n/pt";
import { adminCalls, STAFF_TOKEN, staffFetch, type StaffFetch } from "../test/adminFixtures";
import { clock, errorResponse, json } from "../test/networkFixtures";
import { switchToPortuguese } from "../test/appMenu";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";

// Staff accounts of `GET /api/v1/admin/accounts?role=staff` in core-v1.yaml, oldest first.
const BOOTSTRAP: Account = {
  account_id: STAFF_ID,
  email: "ops@example.org",
  display_name: "Operations",
  role: "staff",
  created_at: "2026-11-02T09:00:00Z",
};
const RUI: Account = {
  account_id: "3c6e9f2a-4b7d-4e1a-9c8f-5d2b7a0e3f61",
  email: "rui@example.org",
  display_name: "Rui",
  role: "staff",
  created_at: "2026-12-07T10:00:00Z",
};
const PATH = "/api/v1/admin/accounts";
const PASSWORD = "correct-horse-battery";

type Answer = (body: Record<string, string>) => Response;

/** A core that lists its staff accounts and answers each creation from `answers`, then with 201. */
function accountsCore(answers: Answer[] = [], listAnswers: Array<() => Response> = []) {
  const accounts: Account[] = [BOOTSTRAP];
  const fetchMock = staffFetch((url, init) => {
    if (url.host !== "core" || url.pathname !== PATH) {
      return undefined;
    }
    if ((init?.method ?? "GET") === "GET") {
      const next = listAnswers.shift();
      return next ? next() : json({ items: accounts });
    }
    const body = JSON.parse(String(init?.body)) as Record<string, string>;
    const answer = answers.shift();
    if (answer) {
      return answer(body);
    }
    const created = { ...RUI, email: body.email, display_name: body.display_name };
    accounts.push(created);
    return json(created, 201);
  });
  return { fetchMock, accounts };
}

function renderAt(path: string, fetchMock: StaffFetch, token: string | null = STAFF_TOKEN) {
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
  render(
    <I18nProvider>
      <App clients={clients} nowSeconds={clock} />
    </I18nProvider>
  );
}

const form = () => screen.getByRole("region", { name: "New staff account" });

function fill(values: Partial<Record<"email" | "name" | "password" | "repeat", string>>) {
  const f = within(form());
  const set = (label: string, value?: string) => {
    if (value !== undefined) {
      fireEvent.change(f.getByLabelText(label), { target: { value } });
    }
  };
  set("Email", values.email);
  set("Display name", values.name);
  set("Initial password", values.password);
  set("Repeat the initial password", values.repeat);
}

// An email input drops surrounding spaces itself, as browsers do; the name keeps them until sending.
const fillValid = () =>
  fill({ email: "  rui@example.org ", name: " Rui ", password: PASSWORD, repeat: PASSWORD });

const submit = () => fireEvent.click(within(form()).getByRole("button", { name: "Create staff account" }));

const posts = (fetchMock: StaffFetch) => adminCalls(fetchMock, PATH, "POST");

const listed = async () =>
  (await screen.findAllByTestId("staff-account")).map((row) => row.querySelector("td")?.textContent);

const inputs = () => ({
  email: (within(form()).getByLabelText("Email") as HTMLInputElement).value,
  name: (within(form()).getByLabelText("Display name") as HTMLInputElement).value,
  password: (within(form()).getByLabelText("Initial password") as HTMLInputElement).value,
});

describe("Staff accounts screen", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_acc_04_staff_list_staff_accounts", async () => {
    const { fetchMock, accounts } = accountsCore();
    accounts.push(RUI);
    renderAt("/staff", fetchMock);

    const menu = await screen.findByRole("navigation", { name: "Staff sections" });
    fireEvent.click(within(menu).getByRole("link", { name: "Staff accounts" }));
    // The title sits above the blocks, which are named after what they do (redesign-web-shell TD-017).
    expect(await screen.findByRole("heading", { level: 2, name: "Staff accounts" })).toBeInTheDocument();

    expect(await listed()).toEqual(["ops@example.org", "rui@example.org"]);
    const rui = screen.getAllByTestId("staff-account")[1];
    expect(within(rui).getByRole("rowheader", { name: "Rui" })).toBeInTheDocument();
    // 10:00 UTC on 7 December is 10:00 in Lisbon (winter time).
    expect(within(rui).getAllByRole("cell")[1]).toHaveTextContent(/7 Dec 2026.*10:00/);
    const table = within(screen.getByRole("region", { name: "Who has staff access" })).getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual([
      "Display name",
      "Email",
      "Created",
    ]);
    const [read] = adminCalls(fetchMock, PATH);
    expect(read.url.search).toBe("?role=staff");
    expect(read.headers.Authorization).toBe(`Bearer ${STAFF_TOKEN}`);
  });

  it("test_fr_acc_04_staff_create_staff_account", async () => {
    const { fetchMock } = accountsCore();
    renderAt("/staff/accounts", fetchMock);
    expect(await listed()).toEqual(["ops@example.org"]);

    fillValid();
    submit();

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Staff account created: rui@example.org" + en["staff.accounts.shareHint"]
    );
    const [post] = posts(fetchMock);
    expect(posts(fetchMock)).toHaveLength(1);
    expect(post.headers.Authorization).toBe(`Bearer ${STAFF_TOKEN}`);
    // Trimmed email and name, the password exactly as typed, and no role.
    expect(post.body).toEqual({ email: "rui@example.org", password: PASSWORD, display_name: "Rui" });
    await waitFor(async () => expect(await listed()).toEqual(["ops@example.org", "rui@example.org"]));
    expect(inputs()).toEqual({ email: "", name: "", password: "" });
  });

  it("test_nfr_sec_06_password_not_shown_after_creation", async () => {
    const { fetchMock } = accountsCore();
    renderAt("/staff/accounts", fetchMock);
    await listed();

    fillValid();
    submit();
    await screen.findByRole("status");

    expect(document.body.textContent).not.toContain(PASSWORD);
    for (const input of Array.from(document.querySelectorAll("input"))) {
      expect(input.value).not.toContain(PASSWORD);
    }
    expect(window.location.href).not.toContain(PASSWORD);
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain(PASSWORD);
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(PASSWORD);
    expect(within(form()).getByLabelText("Initial password")).toHaveAttribute("type", "password");
    expect(within(form()).getByLabelText("Repeat the initial password")).toHaveAttribute("type", "password");
  });

  it("test_fr_acc_04_taken_email_keeps_input", async () => {
    const { fetchMock } = accountsCore([
      () => errorResponse("EMAIL_ALREADY_REGISTERED", 409, "cid-taken"),
      () => errorResponse("VALIDATION_ERROR", 400, "cid-invalid"),
    ]);
    renderAt("/staff/accounts", fetchMock);
    await listed();

    fillValid();
    submit();
    const taken = await screen.findByRole("alert");
    expect(taken).toHaveTextContent(en["staff.error.emailTaken"]);
    expect(taken).toHaveTextContent("cid-taken");
    expect(within(taken).queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
    expect(inputs()).toEqual({ email: "rui@example.org", name: " Rui ", password: PASSWORD });

    submit();
    expect(await screen.findByText(new RegExp(en["staff.error.validation"].slice(0, 20)))).toBeInTheDocument();
    expect(inputs()).toEqual({ email: "rui@example.org", name: " Rui ", password: PASSWORD });
    expect(posts(fetchMock)).toHaveLength(2);
    expect(await listed()).toEqual(["ops@example.org"]);
  });

  it("test_fr_acc_02_broken_rules_send_nothing", async () => {
    const { fetchMock } = accountsCore();
    renderAt("/staff/accounts", fetchMock);
    await listed();

    const cases: Array<[Parameters<typeof fill>[0], string]> = [
      [{ email: "rui.example.org", name: "Rui", password: PASSWORD, repeat: PASSWORD }, en["staff.rule.email"]],
      [{ email: "rui@example", name: "Rui", password: PASSWORD, repeat: PASSWORD }, en["staff.rule.email"]],
      [{ email: "rui@example.org", name: "   ", password: PASSWORD, repeat: PASSWORD }, en["staff.rule.displayName"]],
      [{ email: "rui@example.org", name: "Rui", password: "x".repeat(11), repeat: "x".repeat(11) }, en["staff.rule.password"]],
      [{ email: "rui@example.org", name: "Rui", password: PASSWORD, repeat: `${PASSWORD}!` }, en["staff.rule.passwordsDiffer"]],
    ];
    for (const [values, message] of cases) {
      fill(values);
      submit();
      expect(within(form()).getByRole("alert")).toHaveTextContent(message);
      expect(inputs().email).toBe(values.email);
    }
    expect(posts(fetchMock)).toHaveLength(0);
  });

  it("test_nfr_com_06_unconfirmed_staff_account_creation_offers_send_again", async () => {
    // The first creation was committed, but its answer was lost: core answered 503 to the client.
    const { fetchMock, accounts } = accountsCore([
      (body) => {
        accounts.push({ ...RUI, email: body.email });
        return errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-down");
      },
      // Core keeps the email unique, so the repeat is refused.
      () => errorResponse("EMAIL_ALREADY_REGISTERED", 409, "cid-repeat"),
    ]);
    renderAt("/staff/accounts", fetchMock);
    await listed();

    fillValid();
    submit();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(en["staff.error.unconfirmedUniqueCreate"]);
    // The list was reloaded and shows the account; the input is kept.
    await waitFor(async () => expect(await listed()).toEqual(["ops@example.org", "rui@example.org"]));
    expect(inputs()).toEqual({ email: "rui@example.org", name: " Rui ", password: PASSWORD });

    // Sending again reaches core with the same body; core keeps the email unique.
    const readsBefore = adminCalls(fetchMock, PATH, "GET").length;
    fireEvent.click(within(alert).getByRole("button", { name: "Send again" }));
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(2));
    expect(posts(fetchMock)[1].body).toEqual(posts(fetchMock)[0].body);

    // The refusal points at the account the earlier attempt made, not at another email (TD-003), and the list is
    // read again so the person can see it there.
    const repeat = await screen.findByText(en["staff.error.emailTakenAfterResend"], { exact: false });
    const refusal = repeat.closest("[role=alert]") as HTMLElement;
    expect(refusal).toHaveTextContent("cid-repeat");
    expect(refusal).not.toHaveTextContent(en["staff.error.emailTaken"]);
    expect(within(refusal).queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
    await waitFor(() => expect(adminCalls(fetchMock, PATH, "GET").length).toBeGreaterThan(readsBefore));
    expect(await listed()).toEqual(["ops@example.org", "rui@example.org"]);
    expect(inputs()).toEqual({ email: "rui@example.org", name: " Rui ", password: PASSWORD });
  });

  it("test_nfr_com_05_staff_account_list_unavailable_keeps_form", async () => {
    // The first read and the reload after the creation find core down on both attempts (one retry each).
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-list");
    const { fetchMock } = accountsCore([], [down, down, down, down]);
    renderAt("/staff/accounts", fetchMock);

    const list = await screen.findByRole("region", { name: "Who has staff access" });
    const alert = await within(list).findByRole("alert");
    expect(alert).toHaveTextContent("cid-list");
    // The form still works while the list is down.
    fillValid();
    submit();
    expect(await screen.findByRole("status")).toHaveTextContent("rui@example.org");

    await waitFor(() => expect(adminCalls(fetchMock, PATH, "GET")).toHaveLength(4));
    const stillDown = await within(list).findByRole("alert");
    expect(screen.queryAllByTestId("staff-account")).toHaveLength(0);
    fireEvent.click(within(stillDown).getByRole("button", { name: "Retry" }));
    await waitFor(async () => expect(await listed()).toEqual(["ops@example.org", "rui@example.org"]));
  });

  it("test_fr_acc_04_staff_accounts_need_staff_role", async () => {
    for (const token of [tokenFor(PASSENGER_ID, "passenger"), null]) {
      cleanup();
      window.sessionStorage.clear();
      const { fetchMock } = accountsCore();
      renderAt("/staff/accounts", fetchMock, token);

      expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Staff accounts" })).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Initial password")).not.toBeInTheDocument();
      expect(adminCalls(fetchMock, PATH)).toHaveLength(0);
    }
  });

  it("test_nfr_sec_01_staff_account_creation_401_and_403", async () => {
    let core = accountsCore([() => errorResponse("FORBIDDEN", 403)]);
    renderAt("/staff/accounts", core.fetchMock);
    await listed();
    fillValid();
    submit();
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(STAFF_TOKEN);

    cleanup();
    window.sessionStorage.clear();
    core = accountsCore([() => errorResponse("AUTHENTICATION_REQUIRED", 401)]);
    renderAt("/staff/accounts", core.fetchMock);
    await listed();
    fillValid();
    submit();
    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });

  it("test_nfr_usa_01_staff_account_password_show_button", async () => {
    const { fetchMock } = accountsCore();
    renderAt("/staff/accounts", fetchMock);
    await listed();
    // The initial password can be shown to check it; its repeat cannot (redesign-web-shell TD-018).
    const toggle = within(form()).getByRole("button", { name: "Show password" });
    const password = within(form()).getByLabelText("Initial password");
    expect(password.parentElement).toContainElement(toggle);
    expect(within(form()).getAllByRole("button", { name: "Show password" })).toHaveLength(1);
    fireEvent.change(password, { target: { value: PASSWORD } });
    fireEvent.click(toggle);
    expect(password).toHaveAttribute("type", "text");
    expect(within(form()).getByLabelText("Repeat the initial password")).toHaveAttribute("type", "password");
  });

  it("test_nfr_usa_04_staff_accounts_in_portuguese", async () => {
    const { fetchMock } = accountsCore();
    renderAt("/staff/accounts", fetchMock);
    await listed();

    switchToPortuguese();

    expect(screen.getByRole("heading", { level: 2, name: pt["staff.accounts.title"] })).toBeInTheDocument();
    expect(screen.getByLabelText(pt["staff.accounts.password"])).toBeInTheDocument();
    expect(screen.getByRole("button", { name: pt["staff.accounts.createSubmit"] })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: pt["staff.menu.accounts"] })).toBeInTheDocument();
  });
});
