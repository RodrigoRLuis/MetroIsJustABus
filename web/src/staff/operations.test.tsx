import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import { STAFF_TOKEN, TRIP_STARTED, TRIP_TO_COME } from "../test/adminFixtures";
import { clock, errorResponse, json, LINE_3, SANTOS, SODRE } from "../test/networkFixtures";
import {
  ACTIVE_DELAY,
  callsTo,
  HISTORY,
  notServed,
  opsFetch,
  type OpsFetch,
  PLANNED,
  RESOLVED,
  STAFF_TICKET,
  UNPUBLISHED_TYPE,
} from "../test/opsFixtures";
import { PASSENGER_ID, RETIRED_TYPE, SINGLE, tokenFor } from "../test/ticketFixtures";
import { DAY_TRIPS, type StaffHandler } from "../test/adminFixtures";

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

/** Answers one operation from a list of responses, one per call, then falls back to the fixtures. */
function answers(
  host: "core" | "ticketing",
  method: string,
  pathname: string,
  ...responses: Array<() => Response>
): StaffHandler {
  let call = 0;
  return (url, init) =>
    url.host === host &&
    url.pathname === pathname &&
    (init?.method ?? "GET") === method &&
    call < responses.length
      ? responses[call++]()
      : undefined;
}

/** The list item holding `text`, once it is shown. */
const item = (testId: string, text: string) =>
  waitFor(() => {
    const found = screen.queryAllByTestId(testId).find((li) => li.textContent?.includes(text));
    if (!found) {
      throw new Error(`No ${testId} with "${text}"`);
    }
    return found;
  });

const region = (name: string) => screen.getByRole("region", { name });
/** A count grid's figures as "name: value", in order (redesign-web-shell TD-017). */
const stats = (grid: HTMLElement) => {
  const values = within(grid).getAllByRole("definition");
  return within(grid)
    .getAllByRole("term")
    .map((term, i) => `${term.textContent}: ${values[i].textContent}`);
};

/** The row under an item's row, holding its edit form or its confirmation once opened (TD-017). */
const panelOf = (row: HTMLElement) => {
  const panel = row.nextElementSibling as HTMLElement | null;
  expect(panel).toHaveAttribute("data-row-panel");
  return panel!;
};
const type = (label: HTMLElement, value: string) => fireEvent.change(label, { target: { value } });
/** Picks `value` in a select whose options load from a read. A slow run can show the select before its
 * options, and jsdom drops a value that has no option, so wait for the option first. */
const choose = async (select: HTMLElement, value: string) => {
  await waitFor(() => expect(select.querySelector(`option[value="${value}"]`)).not.toBeNull());
  type(select, value);
};
const DISRUPTIONS_PATH = "/api/v1/admin/disruptions";

describe("Staff operation screens", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  // ---- Access (TD-001) ----

  it("test_fr_acc_04_operation_screens_need_staff_role", async () => {
    const paths = [
      "/staff/disruptions",
      `/staff/disruptions/${PLANNED.disruption_id}`,
      "/staff/ticket-types",
      "/staff/tickets",
      "/staff/validations",
      "/staff/occupancy",
      "/staff/activity",
    ];
    for (const token of [tokenFor(PASSENGER_ID, "passenger"), null]) {
      for (const path of paths) {
        cleanup();
        window.sessionStorage.clear();
        const fetchMock = renderStaff(path, opsFetch(), token);
        expect(
          await screen.findByRole("heading", { level: 2, name: "Staff access required" })
        ).toBeInTheDocument();
        expect(callsTo(fetchMock, "core").filter((c) => c.url.pathname.includes("/admin/"))).toHaveLength(0);
        expect(callsTo(fetchMock, "ticketing").filter((c) => c.url.pathname.includes("/admin/"))).toHaveLength(0);
      }
    }

    cleanup();
    window.sessionStorage.clear();
    renderStaff("/staff");
    await screen.findByRole("heading", { level: 2, name: "Staff Operations" });
    const menu = screen.getByRole("navigation", { name: "Staff sections" });
    for (const name of ["Disruptions", "Ticket types", "Tickets", "Validations", "Occupancy", "Past activity"]) {
      expect(within(menu).getByRole("link", { name })).toBeInTheDocument();
    }
  });

  // ---- Disruptions ----

  it("test_fr_dis_02_staff_list_resolved_disruptions_with_paging", async () => {
    let fetchMock = renderStaff("/staff/disruptions");
    expect(await item("staff-disruption", PLANNED.description)).toBeInTheDocument();
    expect(await item("staff-disruption", RESOLVED.description)).toBeInTheDocument();
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH)[0].headers.Authorization).toBe(`Bearer ${STAFF_TOKEN}`);

    type(within(region("All disruptions")).getByLabelText("Status"), "resolved");
    await waitFor(() => expect(screen.getAllByTestId("staff-disruption")).toHaveLength(1));
    expect(screen.getByTestId("staff-disruption")).toHaveTextContent("Resolved");
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH).at(-1)!.url.searchParams.get("status")).toBe("resolved");

    // A next page is read with its cursor and the same filters (TD-007).
    cleanup();
    fetchMock = renderStaff(
      "/staff/disruptions",
      opsFetch((url, init) => {
        if (url.host !== "core" || url.pathname !== DISRUPTIONS_PATH || init?.method === "POST") {
          return undefined;
        }
        return url.searchParams.get("cursor") === "page-2"
          ? json({ items: [RESOLVED], next_cursor: null })
          : json({ items: [PLANNED], next_cursor: "page-2" });
      })
    );
    await item("staff-disruption", PLANNED.description);
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await item("staff-disruption", RESOLVED.description)).toBeInTheDocument();
    expect(screen.getAllByTestId("staff-disruption")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "GET").at(-1)!.url.searchParams.get("cursor")).toBe(
      "page-2"
    );
  });

  it("test_fr_dis_02_disruption_list_down_offers_retry", async () => {
    renderStaff(
      "/staff/disruptions",
      opsFetch(
        answers(
          "core",
          "GET",
          DISRUPTIONS_PATH,
          () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-down"),
          () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-down")
        )
      )
    );
    const list = region("All disruptions");
    expect(await within(list).findByText(/temporarily unavailable.*cid-down/)).toBeInTheDocument();
    // Announced to assistive technology (NFR-USA-03).
    expect(within(list).getByRole("alert")).toHaveTextContent(/temporarily unavailable.*cid-down/);
    fireEvent.click(within(list).getByRole("button", { name: "Retry" }));
    expect(await item("staff-disruption", PLANNED.description)).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Staff sections" })).toBeInTheDocument();
  });

  it("test_fr_dis_01_staff_register_line_cancellation_after_preview", async () => {
    const fetchMock = renderStaff("/staff/disruptions");
    const form = region("Register a disruption");
    const lines = await within(form).findByRole("group", { name: "Lines" });
    // Only active lines can be named; line 7 is deactivated.
    expect(within(lines).queryByLabelText(/Praça do Comércio - Belém/)).not.toBeInTheDocument();
    fireEvent.click(within(lines).getByLabelText(/3 Praça do Comércio - Alcântara/));
    type(within(form).getByLabelText("Description for passengers"), "  Line 3 does not run during the march. ");
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-08T06:00");
    type(within(form).getByLabelText("Ends (Lisbon time, optional)"), "2026-12-08T20:00");

    fireEvent.click(within(form).getByRole("button", { name: "Preview affected trips" }));
    expect(await within(form).findByText("It would affect: 1 lines, 1 stops, 1 trips")).toBeInTheDocument();
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));
    expect(await screen.findByText("Disruption registered.")).toBeInTheDocument();

    const expected = {
      type: "cancellation",
      description: "Line 3 does not run during the march.",
      starts_at: "2026-12-08T06:00:00Z",
      ends_at: "2026-12-08T20:00:00Z",
      line_ids: [LINE_3],
    };
    expect(callsTo(fetchMock, "core", `${DISRUPTIONS_PATH}/preview`)[0].body).toEqual(expected);
    const [register] = callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST");
    expect(register.body).toEqual(expected);
    expect(register.headers["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
    // The list reloads, and the form is empty for the next registration. The reload's read starts after the render
    // that shows the confirmation, so it is awaited rather than counted at once.
    await waitFor(() => expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "GET").length).toBeGreaterThanOrEqual(2));
    expect(within(region("Register a disruption")).getByLabelText("Description for passengers")).toHaveValue("");
  });

  it("test_fr_dis_01_form_asks_for_type_scope", async () => {
    const fetchMock = renderStaff("/staff/disruptions");
    const form = region("Register a disruption");
    await within(form).findByRole("group", { name: "Lines" });
    type(within(form).getByLabelText("Description for passengers"), "Delayed by traffic.");
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-07T07:00");

    // A delay: one trip, the stop it applies from, and the minutes.
    type(within(form).getByLabelText("Type"), "delay");
    expect(within(form).queryByRole("group", { name: "Lines" })).not.toBeInTheDocument();
    const trip = within(form).getByRole("group", { name: "Trip" });
    await choose(within(trip).getByLabelText("Line"), LINE_3);
    fireEvent.click(await within(trip).findByLabelText("Trip at 07:15"));
    type(within(form).getByLabelText("Delayed from stop"), "1");
    type(within(form).getByLabelText("Delay in minutes"), "10");
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));
    await screen.findByText("Disruption registered.");
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")[0].body).toEqual({
      type: "delay",
      description: "Delayed by traffic.",
      starts_at: "2026-12-07T07:00:00Z",
      ends_at: null,
      trip_ids: [TRIP_STARTED],
      delay_minutes: 10,
      delay_from_sequence: 1,
    });

    // A diversion: lines, the stops not served from those lines, and an optional alternative.
    const next = region("Register a disruption");
    type(within(next).getByLabelText("Type"), "diversion");
    expect(within(next).getByText("Choose the lines first to pick the stops not served.")).toBeInTheDocument();
    fireEvent.click(within(within(next).getByRole("group", { name: "Lines" })).getByLabelText(/3 Praça/));
    const stops = within(next).getByRole("group", { name: "Stops not served" });
    fireEvent.click(within(stops).getByLabelText("Santos"));
    type(within(stops).getByLabelText("Alternative stop: Santos"), SODRE);
    type(within(next).getByLabelText("Description for passengers"), "Santos is closed.");
    type(within(next).getByLabelText("Starts (Lisbon time)"), "2026-12-08T06:00");
    fireEvent.click(within(next).getByRole("button", { name: "Preview affected trips" }));
    await within(next).findByText(/It would affect/);
    expect(callsTo(fetchMock, "core", `${DISRUPTIONS_PATH}/preview`)[0].body).toEqual({
      type: "diversion",
      description: "Santos is closed.",
      starts_at: "2026-12-08T06:00:00Z",
      ends_at: null,
      line_ids: [LINE_3],
      stops: [{ stop_id: SANTOS, alternative_stop_id: SODRE }],
    });
  });

  it("test_fr_dis_01_trip_picker_searched_and_shown_in_steps", async () => {
    // A busy day: 20 trips, one every half hour from 06:00 (Lisbon is UTC+0 in December).
    const many = Array.from({ length: 20 }, (_, i) => {
      const at = new Date(Date.UTC(2026, 11, 7, 6, 30 * i)).toISOString().replace(".000Z", "Z");
      return {
        ...DAY_TRIPS[0],
        trip_id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`,
        stops: [{ ...DAY_TRIPS[0].stops[0], scheduled_at: at, expected_at: at }],
      };
    });
    const fetchMock = renderStaff(
      "/staff/disruptions",
      opsFetch((url) =>
        url.host === "core" && url.pathname === "/api/v1/trips" ? json({ items: many, next_cursor: null }) : undefined
      )
    );
    const form = region("Register a disruption");
    await within(form).findByRole("group", { name: "Lines" });
    type(within(form).getByLabelText("Type"), "delay");
    const trip = within(form).getByRole("group", { name: "Trip" });
    await choose(within(trip).getByLabelText("Line"), LINE_3);

    // Fifteen first, then Show more adds the rest (redesign-web-shell TD-011).
    await within(trip).findByLabelText("Trip at 06:00");
    expect(within(trip).getAllByRole("radio")).toHaveLength(15);
    fireEvent.click(within(trip).getByRole("button", { name: "Show more (5 left)" }));
    expect(within(trip).getAllByRole("radio")).toHaveLength(20);
    expect(within(trip).queryByRole("button", { name: /Show more/ })).not.toBeInTheDocument();

    // Searched by departure time; Enter searches without registering the disruption.
    const search = within(trip).getByRole("search");
    type(within(search).getByLabelText("Search trips by departure time"), "15:");
    fireEvent.keyDown(within(search).getByLabelText("Search trips by departure time"), { key: "Enter" });
    expect(within(trip).getAllByRole("radio").map((r) => r.closest("label")?.textContent?.trim())).toEqual([
      "Trip at 15:00",
      "Trip at 15:30",
    ]);
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(0);
    type(within(search).getByLabelText("Search trips by departure time"), "23:");
    fireEvent.click(within(search).getByRole("button", { name: "Search" }));
    expect(within(trip).getByRole("status")).toHaveTextContent("Nothing matches your search.");
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(0);
  });

  it("test_fr_dis_01_disruption_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/disruptions");
    const form = region("Register a disruption");
    await within(form).findByRole("group", { name: "Lines" });
    const submit = () => fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));

    submit();
    // An empty form lists everything missing at once, in the form's order (TD-021).
    const all = await within(form).findByRole("alert");
    expect(all).toHaveTextContent("Fix these before sending:");
    expect(within(all).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Enter a passenger-facing description of up to 2000 characters.",
      "Enter when the disruption starts.",
      "Choose at least one line.",
    ]);
    type(within(form).getByLabelText("Description for passengers"), "Road works.");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("Enter when the disruption starts.");
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-08T10:00");
    type(within(form).getByLabelText("Ends (Lisbon time, optional)"), "2026-12-08T09:00");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("The end must be after the start.");
    type(within(form).getByLabelText("Ends (Lisbon time, optional)"), "");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("Choose at least one line.");

    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(0);
    expect(callsTo(fetchMock, "core", `${DISRUPTIONS_PATH}/preview`)).toHaveLength(0);
  });

  it("test_nfr_dat_03_disruption_window_on_dst_day", async () => {
    const fetchMock = renderStaff("/staff/disruptions");
    const form = region("Register a disruption");
    fireEvent.click(within(await within(form).findByRole("group", { name: "Lines" })).getByLabelText(/3 Praça/));
    type(within(form).getByLabelText("Description for passengers"), "Night works.");
    // 2027-03-28: Lisbon moves its clocks from 01:00 to 02:00, so 01:30 never happens.
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2027-03-28T01:30");
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("That time does not exist in Lisbon");
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(0);

    type(within(form).getByLabelText("Starts (Lisbon time)"), "2027-03-28T00:30");
    type(within(form).getByLabelText("Ends (Lisbon time, optional)"), "2027-03-28T03:00");
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));
    await screen.findByText("Disruption registered.");
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")[0].body).toMatchObject({
      starts_at: "2027-03-28T00:30:00Z",
      ends_at: "2027-03-28T02:00:00Z",
    });
  });

  it("test_nfr_com_06_unconfirmed_registration_resent_with_same_key", async () => {
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503);
    const fetchMock = renderStaff("/staff/disruptions", opsFetch(answers("core", "POST", DISRUPTIONS_PATH, down, down)));
    const fill = async (description: string) => {
      const form = region("Register a disruption");
      fireEvent.click(within(await within(form).findByRole("group", { name: "Lines" })).getByLabelText(/3 Praça/));
      type(within(form).getByLabelText("Description for passengers"), description);
      type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-08T06:00");
    };
    const register = () =>
      fireEvent.click(within(region("Register a disruption")).getByRole("button", { name: "Register disruption" }));
    await fill("Line 3 cancelled.");
    const listReads = callsTo(fetchMock, "core", DISRUPTIONS_PATH, "GET").length;
    register();

    expect(await screen.findByText(/The creation was not confirmed.*will not be created twice/)).toBeInTheDocument();
    await waitFor(() =>
      expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "GET").length).toBeGreaterThan(listReads)
    );
    // "Send again", then the form's own button with the unchanged draft: both reuse the key (TD-002).
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    await waitFor(() => expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(2));
    await screen.findByRole("button", { name: "Send again" });
    register();
    expect(await screen.findByText("Disruption registered.")).toBeInTheDocument();
    const sent = callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST");
    expect(sent).toHaveLength(3);
    expect(new Set(sent.map((c) => c.headers["Idempotency-Key"])).size).toBe(1);
    expect(sent.every((c) => JSON.stringify(c.body) === JSON.stringify(sent[0].body))).toBe(true);

    // A new draft after a success gets a new key.
    await fill("Line 3 cancelled again.");
    register();
    await waitFor(() => expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")).toHaveLength(4));
    expect(callsTo(fetchMock, "core", DISRUPTIONS_PATH, "POST")[3].headers["Idempotency-Key"]).not.toBe(
      sent[0].headers["Idempotency-Key"]
    );
  });

  it("test_fr_dis_01_invalid_scope_keeps_input", async () => {
    renderStaff(
      "/staff/disruptions",
      opsFetch(
        answers("core", "POST", DISRUPTIONS_PATH, () => errorResponse("INVALID_DISRUPTION_SCOPE", 422, "cid-scope"))
      )
    );
    const form = region("Register a disruption");
    fireEvent.click(within(await within(form).findByRole("group", { name: "Lines" })).getByLabelText(/3 Praça/));
    type(within(form).getByLabelText("Description for passengers"), "Line 3 cancelled.");
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-08T06:00");
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));

    expect(await screen.findByText(/The scope does not fit this type.*cid-scope/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
    expect(within(region("Register a disruption")).getByLabelText("Description for passengers")).toHaveValue(
      "Line 3 cancelled."
    );
  });

  it("test_fr_dis_02_staff_extend_and_resolve_disruption", async () => {
    let resolved = false;
    const path = `${DISRUPTIONS_PATH}/${ACTIVE_DELAY.disruption_id}`;
    const fetchMock = renderStaff(
      `/staff/disruptions/${ACTIVE_DELAY.disruption_id}`,
      opsFetch((url, init) => {
        if (url.host !== "core" || !url.pathname.startsWith(path)) return undefined;
        if (url.pathname.endsWith("/resolution")) {
          resolved = true;
          return json({ ...ACTIVE_DELAY, status: "resolved", resolved_at: "2026-12-07T10:00:00Z" });
        }
        if ((init?.method ?? "GET") === "GET" && resolved) {
          return json({ ...ACTIVE_DELAY, status: "resolved", resolved_at: "2026-12-07T10:00:00Z" });
        }
        return undefined;
      })
    );
    expect(await screen.findByRole("heading", { level: 2, name: /Delay\s+In effect now/ })).toBeInTheDocument();
    // The line's name arrives with the line list, which can come after the disruption.
    expect(await screen.findByText("Praça do Comércio - Alcântara", { exact: false })).toBeInTheDocument();

    type(screen.getByLabelText("Ends (Lisbon time, optional)"), "2026-12-07T08:30");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Disruption updated.")).toBeInTheDocument();
    // Only the changed field is sent, as a UTC instant.
    expect(callsTo(fetchMock, "core", path, "PATCH")[0].body).toEqual({ ends_at: "2026-12-07T08:30:00Z" });

    fireEvent.click(await screen.findByRole("button", { name: "Resolve" }));
    fireEvent.click(within(screen.getByRole("group", { name: "Resolve" })).getByRole("button", { name: "Resolve" }));
    expect(await screen.findByText("Disruption resolved.")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: /Delay\s+Resolved/ })).toBeInTheDocument();
    expect(screen.getByText("This disruption is closed and can no longer be changed.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  });

  it("test_fr_dis_02_closed_disruption_reloads", async () => {
    const path = `${DISRUPTIONS_PATH}/${ACTIVE_DELAY.disruption_id}`;
    const fetchMock = renderStaff(
      `/staff/disruptions/${ACTIVE_DELAY.disruption_id}`,
      opsFetch(answers("core", "POST", `${path}/withdrawal`, () => errorResponse("DISRUPTION_CLOSED", 422)))
    );
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw" }));
    fireEvent.click(within(screen.getByRole("group", { name: "Withdraw" })).getByRole("button", { name: "Withdraw" }));

    expect(await screen.findByText(/already resolved or withdrawn/)).toBeInTheDocument();
    await waitFor(() => expect(callsTo(fetchMock, "core", path, "GET")).toHaveLength(2));
  });

  it("test_nfr_com_06_disruption_concurrent_change_offers_retry", async () => {
    const path = `${DISRUPTIONS_PATH}/${ACTIVE_DELAY.disruption_id}`;
    const fetchMock = renderStaff(
      `/staff/disruptions/${ACTIVE_DELAY.disruption_id}`,
      opsFetch(answers("core", "PATCH", path, () => errorResponse("CONCURRENT_CHANGE", 409)))
    );
    type(await screen.findByLabelText("Delay in minutes"), "15");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Nothing was changed; send it again/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    expect(await screen.findByText("Disruption updated.")).toBeInTheDocument();
    const patches = callsTo(fetchMock, "core", path, "PATCH");
    expect(patches.map((c) => c.body)).toEqual([{ delay_minutes: 15 }, { delay_minutes: 15 }]);
  });

  it("test_nfr_sec_01_disruption_update_401_expires_session", async () => {
    const path = `${DISRUPTIONS_PATH}/${ACTIVE_DELAY.disruption_id}`;
    renderStaff(
      `/staff/disruptions/${ACTIVE_DELAY.disruption_id}`,
      opsFetch(answers("core", "PATCH", path, () => errorResponse("UNAUTHORIZED", 401)))
    );
    type(await screen.findByLabelText("Description for passengers"), "Running 15 minutes late.");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    expect(screen.getByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });

  it("test_nfr_sec_01_core_403_on_registration_shows_access_notice", async () => {
    renderStaff(
      "/staff/disruptions",
      opsFetch(answers("core", "POST", DISRUPTIONS_PATH, () => errorResponse("FORBIDDEN", 403)))
    );
    const form = region("Register a disruption");
    fireEvent.click(within(await within(form).findByRole("group", { name: "Lines" })).getByLabelText(/3 Praça/));
    type(within(form).getByLabelText("Description for passengers"), "Line 3 cancelled.");
    type(within(form).getByLabelText("Starts (Lisbon time)"), "2026-12-08T06:00");
    fireEvent.click(within(form).getByRole("button", { name: "Register disruption" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
  });

  // ---- Ticket types ----

  it("test_fr_tkt_01_staff_ticket_types_searched_by_name", async () => {
    renderStaff("/staff/ticket-types");
    await item("staff-ticket-type", "Single journey");
    const box = screen.getByRole("searchbox", { name: "Search ticket types" });
    expect(box.closest("form")).toHaveClass("search-form--sticky");
    fireEvent.change(box, { target: { value: "single" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("staff-ticket-type").map((li) => li.textContent)).toEqual([
      expect.stringContaining("Single journey"),
    ]);
  });

  it("test_fr_tkt_01_staff_create_ticket_type_in_cents_with_key", async () => {
    const fetchMock = renderStaff("/staff/ticket-types");
    await item("staff-ticket-type", "Single journey");
    const form = region("New ticket type");
    type(within(form).getByLabelText("Name"), " Weekly pass ");
    type(within(form).getByLabelText("Price (EUR)"), "1,60");
    type(within(form).getByLabelText("Validity in minutes"), "10080");
    type(within(form).getByLabelText("Permitted journeys"), "30");
    type(within(form).getByLabelText("Conditions of use"), "Valid on all lines");
    fireEvent.click(within(form).getByRole("button", { name: "Create ticket type" }));

    expect(await screen.findByText("Ticket type created.")).toBeInTheDocument();
    const [create] = callsTo(fetchMock, "ticketing", "/api/v1/admin/ticket-types", "POST");
    expect(create.body).toEqual({
      name: "Weekly pass",
      price: { amount: 160, currency: "EUR" },
      validity_minutes: 10080,
      permitted_journeys: 30,
      conditions: "Valid on all lines",
      active: true,
    });
    expect(create.headers["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(create.headers.Authorization).toBe(`Bearer ${STAFF_TOKEN}`);
  });

  it("test_fr_tkt_09_new_revision_keeps_issued_tickets", async () => {
    const fetchMock = renderStaff("/staff/ticket-types");
    const single = await item("staff-ticket-type", "Single journey");
    fireEvent.click(within(single).getByRole("button", { name: "Edit Single journey" }));
    const edit = panelOf(single);
    expect(within(edit).getByText(/Tickets already issued keep the terms they were bought with/)).toBeInTheDocument();
    type(within(edit).getByLabelText("Price (EUR)"), "1.80");
    fireEvent.click(within(edit).getByRole("button", { name: "Publish new terms" }));

    expect(await screen.findByText("New terms published. Tickets already issued keep theirs.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "ticketing", `/api/v1/admin/ticket-types/${SINGLE}`, "PUT")[0].body).toEqual({
      name: "Single journey",
      price: { amount: 180, currency: "EUR" },
      validity_minutes: 60,
      permitted_journeys: 1,
      conditions: "Valid on all lines",
      active: true,
    });
  });

  it("test_fr_tkt_10_staff_reactivate_inactive_type", async () => {
    const fetchMock = renderStaff("/staff/ticket-types");
    const retired = await item("staff-ticket-type", "Old weekly pass");
    expect(retired).toHaveTextContent("Inactive");
    expect(await item("staff-ticket-type", UNPUBLISHED_TYPE)).toHaveTextContent("no published terms");
    fireEvent.click(within(retired).getByRole("button", { name: "Reactivate Old weekly pass" }));

    expect(await screen.findByText("Ticket type reactivated.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "ticketing", `/api/v1/admin/ticket-types/${RETIRED_TYPE}`, "PUT")[0].body).toEqual({
      name: "Old weekly pass",
      price: { amount: 1200, currency: "EUR" },
      validity_minutes: 10080,
      permitted_journeys: 30,
      conditions: "Withdrawn from sale",
      active: true,
    });

    const single = await item("staff-ticket-type", "Single journey");
    fireEvent.click(within(single).getByRole("button", { name: "Deactivate Single journey" }));
    fireEvent.click(within(panelOf(single)).getByRole("button", { name: "Deactivate" }));
    expect(await screen.findByText("Ticket type deactivated.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "ticketing", `/api/v1/admin/ticket-types/${SINGLE}`, "PUT")[0].body).toMatchObject({
      active: false,
    });
  });

  it("test_fr_tkt_01_ticket_type_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/ticket-types");
    await item("staff-ticket-type", "Single journey");
    const form = region("New ticket type");
    // Submitting the form itself: jsdom would stop a click at the inputs' native min rules first.
    const submit = () => fireEvent.submit(form.querySelector("form")!);

    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("Enter a name.");
    type(within(form).getByLabelText("Name"), "Weekly pass");
    for (const price of ["", "1.605", "-1", "one euro"]) {
      type(within(form).getByLabelText("Price (EUR)"), price);
      submit();
      expect(within(form).getByRole("alert")).toHaveTextContent("Enter the price in euros");
    }
    type(within(form).getByLabelText("Price (EUR)"), "12");
    type(within(form).getByLabelText("Validity in minutes"), "0");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("The validity is a whole number of minutes");
    type(within(form).getByLabelText("Validity in minutes"), "60");
    type(within(form).getByLabelText("Permitted journeys"), "1.5");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("The permitted journeys are a whole number");
    type(within(form).getByLabelText("Permitted journeys"), "2");
    type(within(form).getByLabelText("Conditions of use"), "   ");
    submit();
    expect(within(form).getByRole("alert")).toHaveTextContent("Enter the conditions of use.");

    expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/ticket-types", "POST")).toHaveLength(0);
  });

  it("test_nfr_com_06_unconfirmed_ticket_type_creation_resent_with_same_key", async () => {
    const fetchMock = renderStaff(
      "/staff/ticket-types",
      opsFetch(answers("ticketing", "POST", "/api/v1/admin/ticket-types", () => errorResponse("DEPENDENCY_UNAVAILABLE", 503)))
    );
    await item("staff-ticket-type", "Single journey");
    const form = region("New ticket type");
    type(within(form).getByLabelText("Name"), "Weekly pass");
    type(within(form).getByLabelText("Price (EUR)"), "12");
    type(within(form).getByLabelText("Validity in minutes"), "10080");
    type(within(form).getByLabelText("Permitted journeys"), "30");
    type(within(form).getByLabelText("Conditions of use"), "Valid on all lines");
    fireEvent.click(within(form).getByRole("button", { name: "Create ticket type" }));

    expect(await screen.findByText(/The creation was not confirmed.*will not be created twice/)).toBeInTheDocument();
    await waitFor(() =>
      expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/ticket-types", "GET").length).toBeGreaterThan(1)
    );
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    expect(await screen.findByText("Ticket type created.")).toBeInTheDocument();
    const [first, second] = callsTo(fetchMock, "ticketing", "/api/v1/admin/ticket-types", "POST");
    expect(second.headers["Idempotency-Key"]).toBe(first.headers["Idempotency-Key"]);
    expect(second.body).toEqual(first.body);
  });

  it("test_nfr_avl_03_staff_type_list_not_served_falls_back", async () => {
    renderStaff(
      "/staff/ticket-types",
      opsFetch(answers("ticketing", "GET", "/api/v1/admin/ticket-types", () => notServed(405)))
    );
    expect(await screen.findByText(/Inactive types cannot be listed yet/)).toBeInTheDocument();
    expect(await item("staff-ticket-type", "Day pass")).toBeInTheDocument();
    expect(screen.queryByText("Old weekly pass")).not.toBeInTheDocument();
    // Creation is served, so the form stays.
    expect(within(region("New ticket type")).getByRole("button", { name: "Create ticket type" })).toBeInTheDocument();
  });

  // ---- Tickets ----

  it("test_fr_tkt_10_staff_search_tickets_in_period", async () => {
    const fetchMock = renderStaff("/staff/tickets");
    expect(await item("staff-ticket", STAFF_TICKET.ticket_id)).toHaveTextContent(PASSENGER_ID);
    const search = region("Search tickets");
    await choose(within(search).getByLabelText("Ticket type"), SINGLE);
    type(within(search).getByLabelText("Purchased from"), "2026-12-01");
    type(within(search).getByLabelText("Purchased until"), "2026-12-07");
    fireEvent.click(within(search).getByRole("button", { name: "Search" }));

    await waitFor(() => expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/tickets")).toHaveLength(2));
    const query = callsTo(fetchMock, "ticketing", "/api/v1/admin/tickets")[1].url.searchParams;
    expect(query.get("ticket_type_id")).toBe(SINGLE);
    // Lisbon midnight of the first day and of the day after the last, in UTC (TD-004).
    expect(query.get("from")).toBe("2026-12-01T00:00:00Z");
    expect(query.get("until")).toBe("2026-12-08T00:00:00Z");
    const found = await item("staff-ticket", STAFF_TICKET.ticket_id);
    expect(found).toHaveTextContent("Single journey");
    expect(found).toHaveTextContent("Issued");
    // A table like every staff list, one ticket per row (redesign-web-shell TD-017).
    const table = found.closest("table")!;
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual([
      "Ticket type",
      "State",
      "Journeys left",
      "Valid",
      "Ticket ID",
      "Owner account ID",
    ]);
    expect(within(found).getByRole("rowheader")).toHaveTextContent("Single journey");
    expect(within(found).getByRole("rowheader")).toHaveTextContent(/Purchased: /);
  });

  it("test_fr_tkt_10_staff_ticket_period_from_one_end", async () => {
    // A day alone is enough, as on the disruptions search: either end can stay open (redesign-web-shell TD-016).
    const fetchMock = renderStaff("/staff/tickets");
    await item("staff-ticket", STAFF_TICKET.ticket_id);
    const search = region("Search tickets");
    const reads = () => callsTo(fetchMock, "ticketing", "/api/v1/admin/tickets").map((c) => c.url.searchParams);

    type(within(search).getByLabelText("Purchased from"), "2026-12-01");
    fireEvent.click(within(search).getByRole("button", { name: "Search" }));
    await waitFor(() => expect(reads()).toHaveLength(2));
    expect(reads()[1].get("from")).toBe("2026-12-01T00:00:00Z");
    expect(reads()[1].has("until")).toBe(false);

    // To alone, with a time: up to the end of that minute.
    type(within(search).getByLabelText("Purchased from"), "");
    type(within(search).getByLabelText("Purchased until"), "2026-12-07");
    type(within(search).getByLabelText("To time (optional)"), "18:30");
    fireEvent.click(within(search).getByRole("button", { name: "Search" }));
    await waitFor(() => expect(reads()).toHaveLength(3));
    expect(reads()[2].has("from")).toBe(false);
    expect(reads()[2].get("until")).toBe("2026-12-07T18:31:00Z");

    // A time waits for its day: without From, its time field is disabled.
    expect(within(search).getByLabelText("From time (optional)")).toBeDisabled();
  });

  it("test_fr_tkt_10_staff_look_up_ticket", async () => {
    renderStaff("/staff/tickets");
    const lookup = await screen.findByRole("region", { name: "Look a ticket up" });
    type(within(lookup).getByLabelText("Ticket ID"), STAFF_TICKET.ticket_id.toUpperCase());
    fireEvent.click(within(lookup).getByRole("button", { name: "Look up" }));
    expect(await within(lookup).findByTestId("staff-ticket-found")).toHaveTextContent(PASSENGER_ID);

    type(within(lookup).getByLabelText("Ticket ID"), "00000000-0000-4000-8000-000000000000");
    fireEvent.click(within(lookup).getByRole("button", { name: "Look up" }));
    expect(await within(lookup).findByText("No ticket has this ID.")).toBeInTheDocument();

    type(within(lookup).getByLabelText("Ticket ID"), "not-a-ticket");
    fireEvent.click(within(lookup).getByRole("button", { name: "Look up" }));
    expect(within(lookup).getByRole("alert")).toHaveTextContent("UUID format");
  });

  it("test_nfr_avl_03_ticket_consultation_not_served", async () => {
    const fetchMock = renderStaff(
      "/staff/tickets",
      opsFetch(answers("ticketing", "GET", "/api/v1/admin/tickets", notServed, notServed))
    );
    expect(await screen.findByText(/Ticket consultation is not available yet/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Look a ticket up" })).not.toBeInTheDocument();
    expect(callsTo(fetchMock, "ticketing").filter((c) => c.url.pathname.startsWith("/api/v1/admin/tickets/"))).toHaveLength(0);
  });

  it("test_nfr_sec_01_ticketing_403_shows_access_notice", async () => {
    renderStaff(
      "/staff/tickets",
      opsFetch(answers("ticketing", "GET", "/api/v1/admin/tickets", () => errorResponse("FORBIDDEN", 403)))
    );
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
  });

  // ---- Validations ----

  it("test_fr_val_09_staff_filter_validations_with_totals", async () => {
    const fetchMock = renderStaff("/staff/validations");
    // The totals as a grid of counts, each name above its value, announced as they change (TD-017).
    const totals = await screen.findByTestId("validation-totals");
    expect(totals).toHaveAttribute("role", "status");
    expect(stats(totals)).toEqual(["Total: 44", "Accepted: 41", "Rejected: 3"]);
    const rejected = await item("staff-validation", "TICKET_EXHAUSTED");
    expect(rejected).toHaveTextContent("Rejected");
    // The stop shows by id until the stop list arrives, then by name.
    expect(await item("staff-validation", "Santos")).toHaveTextContent("TICKET_EXHAUSTED");
    // The first read runs from today in Lisbon, the end left open (redesign-web-shell TD-016).
    const first = callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")[0];
    expect(first.url.searchParams.get("from")).toBe("2026-12-07T00:00:00Z");
    expect(first.url.searchParams.get("until")).toBeNull();
    expect(screen.getByLabelText("To")).toHaveValue("");
    expect(first.headers.Authorization).toBe(`Bearer ${STAFF_TOKEN}`);

    await choose(screen.getByLabelText("Line"), LINE_3);
    await choose(screen.getByLabelText("Stop"), SODRE);
    type(screen.getByLabelText("Trip ID"), TRIP_TO_COME);
    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    await waitFor(() => expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")).toHaveLength(2));
    const query = callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")[1].url.searchParams;
    expect(query.get("line_id")).toBe(LINE_3);
    expect(query.get("stop_id")).toBe(SODRE);
    expect(query.get("trip_id")).toBe(TRIP_TO_COME);

    type(screen.getByLabelText("Trip ID"), "trip 7");
    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    expect(screen.getByRole("alert")).toHaveTextContent("UUID format");
    expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")).toHaveLength(2);
  });

  it("test_fr_val_09_load_more_keeps_filters", async () => {
    const fetchMock = renderStaff(
      "/staff/validations",
      opsFetch((url) =>
        url.host === "ticketing" && url.pathname === "/api/v1/admin/validations"
          ? url.searchParams.get("cursor") === "v2"
            ? json({ ...HISTORY, validations: HISTORY.validations.slice(1), next_cursor: null })
            : json({ ...HISTORY, validations: HISTORY.validations.slice(0, 1), next_cursor: "v2" })
          : undefined
      )
    );
    await item("staff-validation", "Cais do Sodré");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await item("staff-validation", "TICKET_EXHAUSTED")).toBeInTheDocument();
    expect(screen.getAllByTestId("staff-validation")).toHaveLength(2);
    expect(stats(screen.getByTestId("validation-totals"))).toEqual(["Total: 44", "Accepted: 41", "Rejected: 3"]);
    const [first, more] = callsTo(fetchMock, "ticketing", "/api/v1/admin/validations");
    expect(more.url.searchParams.get("cursor")).toBe("v2");
    more.url.searchParams.delete("cursor");
    expect(more.url.search).toBe(first.url.search);
  });

  it("test_nfr_com_05_validation_read_down_offers_retry", async () => {
    renderStaff(
      "/staff/validations",
      opsFetch(
        answers(
          "ticketing",
          "GET",
          "/api/v1/admin/validations",
          () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-ticketing"),
          () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-ticketing")
        )
      )
    );
    expect(await screen.findByText(/temporarily unavailable.*cid-ticketing/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("validation-totals")).toBeInTheDocument();
  });

  it("test_nfr_sec_01_ticketing_401_expires_session", async () => {
    renderStaff(
      "/staff/validations",
      opsFetch(answers("ticketing", "GET", "/api/v1/admin/validations", () => errorResponse("UNAUTHORIZED", 401)))
    );
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
    expect(screen.getByText(/Your session has expired/)).toBeInTheDocument();
  });

  // ---- Occupancy ----

  it("test_fr_occ_04_staff_consult_trip_occupancy", async () => {
    const fetchMock = renderStaff("/staff/occupancy");
    // What the box is for comes first, before its fields (redesign-web-shell TD-017).
    const box = (await screen.findByLabelText("Line")).closest("section")!;
    expect(box.firstElementChild).toHaveTextContent("Choose a line, a day and one of its trips");
    await choose(await screen.findByLabelText("Line"), LINE_3);
    type(await screen.findByLabelText("Trip"), TRIP_TO_COME);

    const trip = await screen.findByRole("region", { name: "Trip at 18:30" });
    expect(stats(await within(trip).findByTestId("current-occupancy"))).toEqual([
      "Current occupancy: 12",
      "Capacity: 80",
      "Available: 68",
    ]);
    const rows = await within(trip).findAllByTestId("occupancy-observation");
    expect(rows).toHaveLength(2);
    expect(rows[1]).toHaveTextContent("12");
    expect(
      callsTo(fetchMock, "ticketing", `/api/v1/admin/trips/${TRIP_TO_COME}/occupancy`)[0].headers.Authorization
    ).toBe(`Bearer ${STAFF_TOKEN}`);

    type(screen.getByLabelText("Trip"), TRIP_STARTED);
    expect(await screen.findByText("No observations are recorded for this trip.")).toBeInTheDocument();
  });

  it("test_nfr_avl_03_occupancy_down_keeps_trip_list", async () => {
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503);
    renderStaff(
      "/staff/occupancy",
      opsFetch((url) => (url.host === "ticketing" && url.pathname.endsWith("/occupancy") ? down() : undefined))
    );
    await choose(await screen.findByLabelText("Line"), LINE_3);
    type(await screen.findByLabelText("Trip"), TRIP_TO_COME);
    const trip = await screen.findByRole("region", { name: "Trip at 18:30" });
    await waitFor(() => expect(within(trip).getAllByText(/temporarily unavailable/)).toHaveLength(2));
    expect(within(trip).getAllByRole("button", { name: "Retry" })).toHaveLength(2);
    expect(screen.getByLabelText("Trip")).toBeInTheDocument();
  });

  it("test_nfr_sec_01_occupancy_403_shows_access_notice", async () => {
    renderStaff(
      "/staff/occupancy",
      opsFetch(answers("ticketing", "GET", `/api/v1/admin/trips/${TRIP_TO_COME}/occupancy`, () => errorResponse("FORBIDDEN", 403)))
    );
    await choose(await screen.findByLabelText("Line"), LINE_3);
    type(await screen.findByLabelText("Trip"), TRIP_TO_COME);
    expect(await screen.findByRole("heading", { level: 2, name: "Staff access required" })).toBeInTheDocument();
  });

  // ---- Past activity ----

  const showActivity = (first: string, last: string, lineId = "") => {
    type(screen.getByLabelText("From"), first);
    type(screen.getByLabelText("To"), last);
    type(screen.getByLabelText("Line"), lineId);
    fireEvent.click(screen.getByRole("button", { name: "Show activity" }));
  };

  it("test_fr_his_02_staff_consult_week_of_activity", async () => {
    const fetchMock = renderStaff("/staff/activity");
    await screen.findByRole("option", { name: /3 Praça do Comércio - Alcântara/ });
    // To is today and From empty at first: the 31 days ending today (redesign-web-shell TD-016).
    expect(screen.getByLabelText("From")).toHaveValue("");
    expect(screen.getByLabelText("To")).toHaveValue("2026-12-07");
    showActivity("2026-12-01", "2026-12-07", LINE_3);

    // Four counts, each heading above its value (redesign-web-shell TD-017).
    const trips = await screen.findByTestId("activity-trips");
    expect(within(trips).getAllByRole("term").map((dt) => dt.textContent)).toEqual([
      "Total",
      "Scheduled",
      "Cancelled",
      "Withdrawn",
    ]);
    expect(within(trips).getAllByRole("definition").map((dd) => dd.textContent)).toEqual(["3", "2", "1", "0"]);
    expect(await item("activity-disruption", "Resolved")).toBeInTheDocument();
    // The validations as the trips are, a grid of counts (TD-017).
    expect(stats(await screen.findByTestId("activity-validations"))).toEqual([
      "Total: 44",
      "Accepted: 41",
      "Rejected: 3",
    ]);

    const tripRead = callsTo(fetchMock, "core", "/api/v1/trips").at(-1)!.url.searchParams;
    expect(tripRead.get("service_day_from")).toBe("2026-12-01");
    expect(tripRead.get("service_day_to")).toBe("2026-12-07");
    expect(tripRead.get("line_id")).toBe(LINE_3);
    const disruptionRead = callsTo(fetchMock, "core", DISRUPTIONS_PATH).at(-1)!.url.searchParams;
    expect(disruptionRead.get("from")).toBe("2026-12-01T00:00:00Z");
    expect(disruptionRead.get("until")).toBe("2026-12-08T00:00:00Z");
    expect(disruptionRead.get("line_id")).toBe(LINE_3);
    const validationRead = callsTo(fetchMock, "ticketing", "/api/v1/admin/validations").at(-1)!.url.searchParams;
    expect(validationRead.get("from")).toBe("2026-12-01T00:00:00Z");
    expect(validationRead.get("until")).toBe("2026-12-08T00:00:00Z");
    expect(validationRead.get("limit")).toBe("1");
  });

  it("test_nfr_avl_03_activity_validation_section_fails_alone", async () => {
    const down = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503);
    renderStaff(
      "/staff/activity",
      opsFetch(answers("ticketing", "GET", "/api/v1/admin/validations", down, down))
    );
    await screen.findByRole("button", { name: "Show activity" });
    showActivity("2026-12-01", "2026-12-07");
    const validations = await screen.findByRole("region", { name: "Validations" });
    expect(await within(validations).findByText(/temporarily unavailable/)).toBeInTheDocument();
    expect(within(await screen.findByTestId("activity-trips")).getAllByRole("definition")[0]).toHaveTextContent("3");
    expect(await item("activity-disruption", "Resolved")).toBeInTheDocument();
  });

  it("test_nfr_dat_03_activity_period_across_clock_change", async () => {
    const fetchMock = renderStaff("/staff/activity");
    await screen.findByRole("button", { name: "Show activity" });
    // Lisbon moves from UTC+1 to UTC+0 on 2026-10-25, so that day lasts 25 hours.
    showActivity("2026-10-25", "2026-10-25");

    await waitFor(() => expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")).toHaveLength(1));
    for (const read of [
      callsTo(fetchMock, "core", DISRUPTIONS_PATH).at(-1)!.url.searchParams,
      callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")[0].url.searchParams,
    ]) {
      expect(read.get("from")).toBe("2026-10-24T23:00:00Z");
      expect(read.get("until")).toBe("2026-10-26T00:00:00Z");
    }
    const tripRead = callsTo(fetchMock, "core", "/api/v1/trips").at(-1)!.url.searchParams;
    expect(tripRead.get("service_day_from")).toBe("2026-10-25");
    expect(tripRead.get("service_day_to")).toBe("2026-10-25");
  });

  it("test_fr_his_02_period_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/activity");
    await screen.findByRole("button", { name: "Show activity" });
    showActivity("2026-12-07", "2026-12-01");
    expect(screen.getByRole("alert")).toHaveTextContent("The end of the period cannot be before its start.");
    showActivity("2026-11-01", "2026-12-07");
    expect(screen.getByRole("alert")).toHaveTextContent("The period spans at most 31 days.");
    expect(callsTo(fetchMock, "core", "/api/v1/trips")).toHaveLength(0);
    expect(callsTo(fetchMock, "ticketing", "/api/v1/admin/validations")).toHaveLength(0);

    // 31 days, both ends included, is allowed.
    showActivity("2026-11-07", "2026-12-07");
    expect(await screen.findByTestId("activity-trips")).toBeInTheDocument();
  });

  it("test_fr_his_02_trip_page_cap_noted", async () => {
    const fetchMock = renderStaff(
      "/staff/activity",
      opsFetch((url) =>
        url.host === "core" && url.pathname === "/api/v1/trips"
          ? json({ items: [], next_cursor: "more" })
          : undefined
      )
    );
    await screen.findByRole("button", { name: "Show activity" });
    showActivity("2026-12-01", "2026-12-07");
    expect(await screen.findByText("The counts cover the first 2500 trips of the period.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "core", "/api/v1/trips")).toHaveLength(5);
  });
});
