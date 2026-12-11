import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { STAFF_TOKEN, type StaffHandler } from "../test/adminFixtures";
import { clock, errorResponse, json, LINE_3 } from "../test/networkFixtures";
import {
  AUDIT_PAGE_1,
  AUDIT_PAGE_2,
  callsTo,
  OTHER_STAFF_ID,
  opsFetch,
  type OpsFetch,
  RESOLVED_ID,
  SCHEDULE_ID,
} from "../test/opsFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";
import { switchToPortuguese } from "../test/appMenu";

// The staff audit trail screen (FR-HIS-03, #145). NOW is 2026-12-07T10:00:00Z, in Lisbon too (UTC+0 in December).

const AUDIT_PATH = "/api/v1/admin/audit-entries";

function renderStaff(path: string, fetchMock: OpsFetch = opsFetch(), token: string | null = STAFF_TOKEN) {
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
  return fetchMock;
}

/** Answers the audit read from a list of responses, one per call, then falls back to the fixtures. */
function auditAnswers(...responses: Array<() => Response>): StaffHandler {
  let call = 0;
  return (url) =>
    url.host === "core" && url.pathname === AUDIT_PATH && call < responses.length ? responses[call++]() : undefined;
}

const type = (label: HTMLElement, value: string) => fireEvent.change(label, { target: { value } });
const entries = () => screen.getAllByTestId("audit-entry");
const auditReads = (fetchMock: OpsFetch) => callsTo(fetchMock, "core", AUDIT_PATH).map((c) => c.url.searchParams);
const apply = () => fireEvent.click(screen.getByRole("button", { name: "Show changes" }));

describe("Staff audit trail screen", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_his_03_staff_list_audit_trail_newest_first_with_paging", async () => {
    const fetchMock = renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));

    // From a week ago in Lisbon, as UTC, the end left open (redesign-web-shell TD-016); one page of 50.
    const [first] = auditReads(fetchMock);
    expect(first.get("from")).toBe("2026-12-01T00:00:00Z");
    expect(first.get("until")).toBeNull();
    expect(screen.getByLabelText("To")).toHaveValue("");
    expect(first.get("limit")).toBe("50");
    expect(first.get("cursor")).toBeNull();

    // Newest first, each with its Lisbon time, change, item, actor and correlation id.
    const [mine, colleague] = entries();
    expect(mine).toHaveTextContent("Disruption registered");
    expect(within(mine).getByRole("link", { name: "Cancellation: Line 3 cancelled during the march." })).toHaveAttribute(
      "href",
      `/staff/disruptions/${RESOLVED_ID}`
    );
    expect(mine).toHaveTextContent(`By: ${STAFF_ID} (you)`);
    expect(mine).toHaveTextContent("corr-1");
    expect(colleague).toHaveTextContent("Line changed");
    expect(colleague).toHaveTextContent("3 Praça do Comércio - Alcântara");
    expect(colleague).toHaveTextContent(`By: ${OTHER_STAFF_ID}`);
    expect(colleague).not.toHaveTextContent("(you)");
    // The saved result is the full snapshot.
    expect(within(colleague).getByLabelText("Saved result")).toHaveTextContent(`"line_id": "${LINE_3}"`);

    // Load more sends the cursor with the same filters, and appends in order.
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(entries()).toHaveLength(4));
    const second = auditReads(fetchMock).at(-1)!;
    expect(second.get("cursor")).toBe("page-2");
    expect(second.get("from")).toBe("2026-12-01T00:00:00Z");
    expect(second.get("until")).toBeNull();
    expect(entries()[2]).toHaveTextContent("Schedule published");
    expect(within(entries()[2]).getByRole("link", { name: "Line 3 weekdays, December" })).toHaveAttribute(
      "href",
      `/staff/schedules/${SCHEDULE_ID}`
    );
    expect(entries()[3]).toHaveTextContent("Stop deactivated");
    // The last page has no next cursor, so nothing more is offered.
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("test_nfr_sec_06_anonymised_actor_shown_as_such", async () => {
    renderStaff(
      "/staff/audit",
      opsFetch(auditAnswers(() => json({ items: AUDIT_PAGE_2, next_cursor: null })))
    );
    await waitFor(() => expect(entries()).toHaveLength(2));
    const anonymised = entries()[1];
    expect(anonymised).toHaveTextContent("Stop deactivated");
    expect(anonymised).toHaveTextContent("Cais do Sodré");
    expect(anonymised).toHaveTextContent("By: Anonymised account");
    expect(anonymised).not.toHaveTextContent("null");
    // Its snapshot is still shown in full.
    expect(within(anonymised).getByLabelText("Saved result")).toHaveTextContent('"status": "deactivated"');
  });

  it("test_fr_his_03_filters_sent_as_query", async () => {
    const fetchMock = renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));

    type(screen.getByLabelText("Item type"), "line");
    type(screen.getByLabelText("Item ID"), ` ${LINE_3.toUpperCase()} `);
    fireEvent.click(screen.getByRole("button", { name: "Only my changes" }));
    expect(screen.getByLabelText("Staff account ID")).toHaveValue(STAFF_ID);
    type(screen.getByLabelText("From"), "2026-11-01");
    type(screen.getByLabelText("To"), "2026-11-30");
    apply();

    await waitFor(() => expect(auditReads(fetchMock)).toHaveLength(2));
    const read = auditReads(fetchMock)[1];
    expect(read.get("entity_type")).toBe("line");
    expect(read.get("entity_id")).toBe(LINE_3);
    expect(read.get("actor_account_id")).toBe(STAFF_ID);
    expect(read.get("from")).toBe("2026-11-01T00:00:00Z");
    expect(read.get("until")).toBe("2026-12-01T00:00:00Z");
    expect(read.get("cursor")).toBeNull();
    expect(read.get("limit")).toBe("50");
  });

  it("test_nfr_dat_03_audit_period_across_clock_change", async () => {
    const fetchMock = renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));
    // Lisbon moves from UTC+1 to UTC+0 on 2026-10-25, so that day lasts 25 hours.
    type(screen.getByLabelText("From"), "2026-10-25");
    type(screen.getByLabelText("To"), "2026-10-25");
    apply();
    await waitFor(() => expect(auditReads(fetchMock)).toHaveLength(2));
    expect(auditReads(fetchMock)[1].get("from")).toBe("2026-10-24T23:00:00Z");
    expect(auditReads(fetchMock)[1].get("until")).toBe("2026-10-26T00:00:00Z");

    // The spring change: 2026-03-29 lasts 23 hours.
    type(screen.getByLabelText("From"), "2026-03-29");
    type(screen.getByLabelText("To"), "2026-03-29");
    apply();
    await waitFor(() => expect(auditReads(fetchMock)).toHaveLength(3));
    expect(auditReads(fetchMock)[2].get("from")).toBe("2026-03-29T00:00:00Z");
    expect(auditReads(fetchMock)[2].get("until")).toBe("2026-03-29T23:00:00Z");
  });

  it("test_fr_his_02_whole_trail_without_dates", async () => {
    const fetchMock = renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));
    type(screen.getByLabelText("From"), "");
    type(screen.getByLabelText("To"), "");
    apply();
    await waitFor(() => expect(auditReads(fetchMock)).toHaveLength(2));
    expect(auditReads(fetchMock)[1].has("from")).toBe(false);
    expect(auditReads(fetchMock)[1].has("until")).toBe(false);
  });

  it("test_fr_his_03_audit_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));

    type(screen.getByLabelText("Item ID"), "line-3");
    apply();
    expect(screen.getByRole("alert")).toHaveTextContent("Item and account IDs use the UUID format.");
    type(screen.getByLabelText("Item ID"), "");
    type(screen.getByLabelText("Staff account ID"), "someone@example.org");
    apply();
    expect(screen.getByRole("alert")).toHaveTextContent("Item and account IDs use the UUID format.");
    type(screen.getByLabelText("Staff account ID"), "");

    type(screen.getByLabelText("From"), "2026-12-07");
    type(screen.getByLabelText("To"), "2026-12-01");
    apply();
    expect(screen.getByRole("alert")).toHaveTextContent("The end of the period cannot be before its start.");
    expect(auditReads(fetchMock)).toHaveLength(1);

    // A day alone is enough: From alone leaves the end open (redesign-web-shell TD-016).
    type(screen.getByLabelText("To"), "");
    apply();
    await waitFor(() => expect(auditReads(fetchMock)).toHaveLength(2));
    expect(auditReads(fetchMock)[1].get("from")).toBe("2026-12-07T00:00:00Z");
    expect(auditReads(fetchMock)[1].has("until")).toBe(false);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("test_fr_acc_04_audit_trail_needs_staff_role", async () => {
    for (const token of [tokenFor(PASSENGER_ID, "passenger"), null]) {
      cleanup();
      window.sessionStorage.clear();
      const fetchMock = renderStaff("/staff/audit", opsFetch(), token);
      expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
      expect(auditReads(fetchMock)).toHaveLength(0);
    }

    cleanup();
    window.sessionStorage.clear();
    renderStaff("/staff");
    await screen.findByRole("heading", { level: 2, name: "Staff Operations" });
    const menu = screen.getByRole("navigation", { name: "Staff sections" });
    expect(within(menu).getByRole("link", { name: "Audit trail" })).toHaveAttribute("href", "/staff/audit");
  });

  it("test_nfr_sec_01_audit_401_expires_session", async () => {
    renderStaff("/staff/audit", opsFetch(auditAnswers(() => errorResponse("AUTHENTICATION_REQUIRED", 401))));
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    expect(screen.getByText(/Your session has expired/)).toBeInTheDocument();
  });

  it("test_nfr_sec_01_audit_403_shows_access_notice", async () => {
    renderStaff("/staff/audit", opsFetch(auditAnswers(() => errorResponse("FORBIDDEN", 403))));
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    expect(screen.queryByText(/Your session has expired/)).not.toBeInTheDocument();
  });

  it("test_nfr_com_05_audit_read_down_offers_retry", async () => {
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-core");
    renderStaff("/staff/audit", opsFetch(auditAnswers(down, down)));
    expect(await screen.findByText(/temporarily unavailable.*cid-core/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(entries()).toHaveLength(2));
  });

  it("test_fr_his_03_type_outside_contract_shows_raw_type", async () => {
    // A newer core may add item types (#156 adds `account`) before this screen knows them.
    const page = () =>
      json({
        items: [
          {
            ...AUDIT_PAGE_1[0],
            entity_type: "account",
            entity_id: OTHER_STAFF_ID,
            action: "created",
            snapshot: { account_id: OTHER_STAFF_ID, role: "staff", created_at: "2026-12-07T09:00:00Z" },
          },
          { ...AUDIT_PAGE_1[1], action: "merged" },
        ],
        next_cursor: null,
      });
    renderStaff("/staff/audit", opsFetch(auditAnswers(page)));
    await waitFor(() => expect(entries()).toHaveLength(2));
    const [account, line] = entries();
    expect(within(account).getByRole("heading", { level: 3 })).toHaveTextContent("account (created)");
    // The summary line itself falls back to the id, not only the "Item id" line below it.
    const [summaryLine] = Array.from(account.querySelectorAll("p"));
    expect(summaryLine).toHaveTextContent(OTHER_STAFF_ID);
    expect(account).not.toHaveTextContent("undefined");
    expect(within(line).getByRole("heading", { level: 3 })).toHaveTextContent("Line (merged)");
  });

  it("test_nfr_avl_03_failed_load_more_keeps_entries", async () => {
    const first = () => json({ items: AUDIT_PAGE_1, next_cursor: "page-2" });
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-more");
    const fetchMock = renderStaff("/staff/audit", opsFetch(auditAnswers(first, down, down)));
    await waitFor(() => expect(entries()).toHaveLength(2));

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText(/temporarily unavailable.*cid-more/)).toBeInTheDocument();
    expect(entries()).toHaveLength(2);
    expect(entries()[0]).toHaveTextContent("Disruption registered");

    // Retry asks for the same page again and appends it.
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(entries()).toHaveLength(4));
    expect(auditReads(fetchMock).at(-1)!.get("cursor")).toBe("page-2");
  });

  it("test_nfr_usa_04_audit_trail_in_portuguese", async () => {
    renderStaff("/staff/audit");
    await waitFor(() => expect(entries()).toHaveLength(2));
    switchToPortuguese();
    expect(await screen.findByRole("heading", { level: 2, name: "Registo de alterações" })).toBeInTheDocument();
    expect(entries()[0]).toHaveTextContent("Perturbação registada");
    expect(entries()[0]).toHaveTextContent("(si)");
    expect(entries()[1]).toHaveTextContent("Linha alterada");
    fireEvent.click(screen.getByRole("button", { name: "Carregar mais" }));
    await waitFor(() => expect(entries()).toHaveLength(4));
    // Schedule is masculine in Portuguese: the whole phrase is translated, not assembled.
    expect(entries()[2]).toHaveTextContent("Horário publicado");
    expect(entries()[3]).toHaveTextContent("Conta anonimizada");
  });
});
