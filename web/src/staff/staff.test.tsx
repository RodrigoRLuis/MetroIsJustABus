import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { I18nProvider } from "../i18n";
import {
  adminCalls,
  DRAFT_DETAIL,
  DRAFT_ID,
  PUBLISHED_ID,
  STAFF_TOKEN,
  staffFetch,
  TRIP_TO_COME,
  type StaffFetch,
  type StaffHandler,
} from "../test/adminFixtures";
import {
  clock,
  COMERCIO,
  errorResponse,
  json,
  LINE_3,
  SANTOS,
  SODRE,
} from "../test/networkFixtures";
import { PASSENGER_ID, tokenFor } from "../test/ticketFixtures";

function renderStaff(path: string, fetchMock: StaffFetch = staffFetch(), token: string | null = STAFF_TOKEN) {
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
function answers(method: string, pathname: string, ...responses: Array<() => Response>): StaffHandler {
  let call = 0;
  return (url, init) =>
    url.host === "core" &&
    url.pathname === pathname &&
    (init?.method ?? "GET") === method &&
    call < responses.length
      ? responses[call++]()
      : undefined;
}

const gets = (fetchMock: StaffFetch, pathname: string) =>
  fetchMock.mock.calls.filter(
    ([input, init]) => new URL(String(input)).pathname === pathname && (init?.method ?? "GET") === "GET"
  ).length;

const item = async (testId: string, text: string) =>
  (await screen.findAllByTestId(testId)).find((li) => li.textContent?.includes(text))!;

const region = (name: string) => screen.getByRole("region", { name });

/** The row under an item's row, holding its edit form or its confirmation once opened (TD-017). */
const panelOf = (row: HTMLElement) => {
  const panel = row.nextElementSibling as HTMLElement | null;
  expect(panel).toHaveAttribute("data-row-panel");
  return panel!;
};

const SCHEDULE_PATH = `/api/v1/admin/schedules/${DRAFT_ID}`;

describe("Staff network and schedule screens", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  // ---- Access (TD-001) ----

  it("test_fr_acc_04_staff_screens_need_staff_role", async () => {
    let fetchMock = renderStaff("/staff");
    await screen.findByRole("heading", { level: 2, name: "Staff Operations" });
    // The landing screen only describes the sections: they are the grid above it (TD-017).
    const sections = screen.getByRole("navigation", { name: "Staff sections" });
    for (const name of ["Stops", "Lines", "Schedules", "Trips"]) {
      expect(within(sections).getByRole("link", { name })).toBeInTheDocument();
    }
    expect(within(screen.getByRole("main")).getAllByRole("link", { name: "Stops" })).toHaveLength(1);
    fireEvent.click(within(sections).getByRole("link", { name: "Stops" }));
    expect(await item("staff-stop", "Santos")).toBeInTheDocument();
    expect(adminCalls(fetchMock, "/api/v1/admin/stops")[0].headers.Authorization).toBe(
      `Bearer ${STAFF_TOKEN}`
    );

    for (const token of [tokenFor(PASSENGER_ID, "passenger"), null]) {
      cleanup();
      window.sessionStorage.clear();
      fetchMock = renderStaff("/staff/stops", staffFetch(), token);
      expect(
        await screen.findByRole("heading", { level: 2, name: "Staff access required" })
      ).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Staff" })).not.toBeInTheDocument();
      expect(adminCalls(fetchMock)).toHaveLength(0);
    }
    // A visitor is offered the sign-in.
    expect(screen.getByRole("button", { name: "Go to Account sign-in" })).toBeInTheDocument();
  });

  it("test_nfr_sec_01_staff_401_expires_session", async () => {
    renderStaff(
      "/staff/stops",
      staffFetch(answers("GET", "/api/v1/admin/stops", () => errorResponse("UNAUTHORIZED", 401)))
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "Staff access required" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });

  it("test_nfr_sec_01_staff_403_shows_access_notice", async () => {
    renderStaff(
      "/staff/lines",
      staffFetch(answers("GET", "/api/v1/admin/lines", () => errorResponse("FORBIDDEN", 403)))
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "Staff access required" })
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "All lines" })).not.toBeInTheDocument();
  });

  // ---- Stops ----

  it("test_fr_net_01_staff_create_and_edit_stop", async () => {
    const fetchMock = renderStaff("/staff/stops");
    await item("staff-stop", "Santos");

    const create = region("New stop");
    fireEvent.change(within(create).getByLabelText("Name"), { target: { value: "  Belém Novo " } });
    fireEvent.change(within(create).getByLabelText("Latitude"), { target: { value: "38.69" } });
    fireEvent.change(within(create).getByLabelText("Longitude"), { target: { value: "-9.2" } });
    fireEvent.click(within(create).getByRole("button", { name: "Create stop" }));

    expect(await screen.findByText("Stop created.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, "/api/v1/admin/stops", "POST").map((c) => c.body)).toEqual([
      { name: "Belém Novo", latitude: 38.69, longitude: -9.2 },
    ]);
    await waitFor(() => expect(gets(fetchMock, "/api/v1/admin/stops")).toBe(2));

    const santos = await item("staff-stop", "Santos");
    fireEvent.click(within(santos).getByRole("button", { name: "Edit Santos" }));
    // The form opens in its own row under the stop's, which keeps the height every row shares (TD-017).
    const edit = panelOf(santos);
    fireEvent.change(within(edit).getByLabelText("Name"), { target: { value: "Santos-o-Velho" } });
    fireEvent.click(within(edit).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Stop updated.")).toBeInTheDocument();
    // Only the changed field is sent.
    expect(adminCalls(fetchMock, `/api/v1/admin/stops/${SANTOS}`, "PATCH").map((c) => c.body)).toEqual([
      { name: "Santos-o-Velho" },
    ]);
  });

  it("test_nfr_usa_01_staff_grid_hides_on_scroll_down_and_returns_on_scroll_up", async () => {
    // On a phone the grid slides away while scrolling down and comes back on scrolling up; the CSS acts on the frame's
    // class below 48rem only (redesign-web-shell TD-017).
    renderStaff("/staff/stops");
    await item("staff-stop", "Santos");
    const frame = screen.getByRole("navigation", { name: "Staff sections" }).parentElement!;
    const hidden = () => frame.classList.contains("staff-area--nav-hidden");
    const scrollTo = (y: number) =>
      act(() => {
        Object.defineProperty(window, "scrollY", { value: y, configurable: true, writable: true });
        window.dispatchEvent(new Event("scroll"));
      });

    expect(hidden()).toBe(false);
    scrollTo(200);
    expect(hidden()).toBe(true);
    scrollTo(150);
    expect(hidden()).toBe(false);
    scrollTo(400);
    expect(hidden()).toBe(true);
    scrollTo(0);
    expect(hidden()).toBe(false);
  });

  it("test_fr_net_01_staff_screen_title_above_its_blocks", async () => {
    // The section is marked in the grid, its title sits above the first block, and that block is named for what it
    // does; the create button is on the right of the centred form (redesign-web-shell TD-017).
    renderStaff("/staff/stops");
    await item("staff-stop", "Santos");
    const title = screen.getByRole("heading", { level: 2, name: "Stops" });
    expect(title).toHaveClass("page-title");
    expect(title.closest(".card")).toBeNull();
    const sections = screen.getByRole("navigation", { name: "Staff sections" });
    expect(within(sections).getByRole("link", { name: "Stops" })).toHaveAttribute("aria-current", "page");
    expect(within(sections).getAllByRole("link")).toHaveLength(12);
    const create = region("New stop");
    expect(within(create).getByRole("heading", { level: 3, name: "New stop" })).toBeInTheDocument();
    expect(within(create).getByRole("button", { name: "Create stop" }).parentElement).toHaveClass("btn-row--end");
    expect(
      within(region("All stops"))
        .getAllByRole("columnheader")
        .map((header) => header.textContent)
    ).toEqual(["Name", "Position", "Status", "Actions"]);
  });

  it("test_fr_net_01_one_row_panel_at_a_time", async () => {
    // Edit and Deactivate open the stop's panel row and say so; opening one closes the other (TD-017).
    renderStaff("/staff/stops");
    const santos = await item("staff-stop", "Santos");
    const edit = within(santos).getByRole("button", { name: "Edit Santos" });
    const deactivate = within(santos).getByRole("button", { name: "Deactivate Santos" });
    expect(edit).toHaveAttribute("aria-expanded", "false");
    expect(edit).not.toHaveAttribute("aria-controls");

    fireEvent.click(edit);
    const panel = panelOf(santos);
    expect(edit).toHaveAttribute("aria-expanded", "true");
    expect(edit).toHaveAttribute("aria-controls", panel.id);
    expect(within(panel).getByLabelText("Name")).toHaveValue("Santos");
    expect(within(panel).getByRole("cell")).toHaveAttribute("colspan", "4");

    fireEvent.click(deactivate);
    expect(edit).toHaveAttribute("aria-expanded", "false");
    expect(deactivate).toHaveAttribute("aria-expanded", "true");
    expect(within(panelOf(santos)).queryByLabelText("Name")).not.toBeInTheDocument();
    expect(within(panelOf(santos)).getByRole("group", { name: "Deactivate Santos" })).toBeInTheDocument();
    expect(document.querySelectorAll("[data-row-panel]")).toHaveLength(1);

    // The open panel's own button closes it again.
    fireEvent.click(deactivate);
    expect(deactivate).toHaveAttribute("aria-expanded", "false");
    expect(document.querySelectorAll("[data-row-panel]")).toHaveLength(0);

    // Another stop's button moves the panel there; Cancel closes it.
    const sodre = await item("staff-stop", "Cais do Sodré");
    fireEvent.click(within(sodre).getByRole("button", { name: "Edit Cais do Sodré" }));
    expect(document.querySelectorAll("[data-row-panel]")).toHaveLength(1);
    expect(deactivate).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(within(panelOf(sodre)).getByRole("button", { name: "Cancel" }));
    expect(document.querySelectorAll("[data-row-panel]")).toHaveLength(0);
  });

  it("test_fr_net_02_line_row_shows_its_ends_and_stop_count", async () => {
    renderStaff("/staff/lines");
    const line3 = await item("staff-line", "Praça do Comércio - Alcântara");
    expect(line3).toHaveTextContent("Praça do Comércio → Santos (3 stops)");
    expect(within(line3).getByRole("rowheader")).toHaveTextContent("3");
  });

  it("test_fr_net_01_staff_lists_have_a_sticky_search", async () => {
    // Each staff list is searched in the browser, from a form that stays under the top bar (TD-014).
    renderStaff("/staff/stops");
    await item("staff-stop", "Santos");
    const stops = screen.getByRole("searchbox", { name: "Search stops" });
    expect(stops.closest("form")).toHaveClass("search-form--sticky");
    fireEvent.change(stops, { target: { value: "SODRE" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("staff-stop").map((row) => row.querySelector("th")?.textContent)).toEqual([
      expect.stringContaining("Cais do Sodré"),
    ]);
    cleanup();

    renderStaff("/staff/lines");
    await item("staff-line", "Alcântara");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search lines" }), { target: { value: "belem" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("staff-line")).toHaveLength(1);
    expect(screen.getByTestId("staff-line")).toHaveTextContent("Belém");
    cleanup();

    renderStaff("/staff/schedules");
    await screen.findAllByTestId("staff-schedule");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search schedules" }), { target: { value: "no such" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.queryAllByTestId("staff-schedule")).toHaveLength(0);
    expect(screen.getByText("Nothing matches your search.")).toBeInTheDocument();
  });

  it("test_fr_net_01_stop_in_use_stays_active", async () => {
    const fetchMock = renderStaff(
      "/staff/stops",
      staffFetch(
        answers("POST", `/api/v1/admin/stops/${SANTOS}/deactivation`, () =>
          errorResponse("STOP_IN_USE", 422)
        )
      )
    );
    const santos = await item("staff-stop", "Santos");
    fireEvent.click(within(santos).getByRole("button", { name: "Deactivate Santos" }));
    const confirm = within(panelOf(santos)).getByRole("group", { name: "Deactivate Santos" });
    expect(confirm).toHaveTextContent("It cannot be reactivated");
    fireEvent.click(within(confirm).getByRole("button", { name: "Deactivate" }));

    const alert = await screen.findByText(/This stop is still in use/);
    expect(alert).toHaveTextContent("cid-error");
    expect(adminCalls(fetchMock, `/api/v1/admin/stops/${SANTOS}/deactivation`)).toHaveLength(1);
    const row = await item("staff-stop", "Santos");
    expect(row).toHaveTextContent("Active");
    // The answer shows right under the stop's row, where staff pressed Deactivate, not above the list (TD-021).
    expect(alert.closest("tr")).toBe(row.nextElementSibling);
    expect(alert.closest("tr")).toHaveClass("staff-table__feedback");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
  });

  it("test_fr_net_01_deactivated_stop_read_only", async () => {
    renderStaff("/staff/stops");
    const belem = await item("staff-stop", "Belém");

    expect(belem).toHaveTextContent("Deactivated");
    expect(within(belem).queryAllByRole("button")).toHaveLength(0);
  });

  // ---- Lines ----

  /** Sets the stop and travel minutes of each position of a line form. */
  function fillStops(form: HTMLElement, rows: Array<[string, string]>) {
    rows.forEach(([stopId, minutes], index) => {
      if (!within(form).queryByLabelText(`Position ${index + 1}: stop`)) {
        fireEvent.click(within(form).getByRole("button", { name: "Add a stop" }));
      }
      fireEvent.change(within(form).getByLabelText(`Position ${index + 1}: stop`), {
        target: { value: stopId },
      });
      fireEvent.change(within(form).getByLabelText(`Position ${index + 1}: minutes from the first stop`), {
        target: { value: minutes },
      });
    });
  }

  async function lineForm() {
    await screen.findByLabelText("Code");
    return region("New line");
  }

  it("test_fr_net_02_staff_create_line_with_stops", async () => {
    const fetchMock = renderStaff("/staff/lines");
    const form = await lineForm();
    const options = within(within(form).getByLabelText("Position 1: stop"))
      .getAllByRole("option")
      .map((o) => o.textContent);
    // Deactivated stops cannot join a line (STOP_NOT_ACTIVE).
    expect(options).not.toContain("Belém");
    expect(options).toContain("Santos");

    fireEvent.change(within(form).getByLabelText("Code"), { target: { value: "15" } });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Comércio - Santos" } });
    fillStops(form, [
      [COMERCIO, "0"],
      [SODRE, "4"],
      [SANTOS, "9"],
    ]);
    fireEvent.click(within(form).getByRole("button", { name: "Create line" }));

    expect(await screen.findByText("Line created.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, "/api/v1/admin/lines", "POST").map((c) => c.body)).toEqual([
      {
        code: "15",
        name: "Comércio - Santos",
        stops: [
          { stop_id: COMERCIO, travel_minutes: 0 },
          { stop_id: SODRE, travel_minutes: 4 },
          { stop_id: SANTOS, travel_minutes: 9 },
        ],
      },
    ]);
    await waitFor(() => expect(gets(fetchMock, "/api/v1/admin/lines")).toBe(2));
  });

  it("test_fr_net_05_line_stop_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/lines");
    const form = await lineForm();
    fireEvent.change(within(form).getByLabelText("Code"), { target: { value: "15" } });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Rules" } });
    const formElement = within(form).getByRole("button", { name: "Create line" }).closest("form")!;

    const cases: Array<[Array<[string, string]>, string]> = [
      [[[COMERCIO, "0"]], "A line needs at least two stops."],
      [[[COMERCIO, "0"], ["", "4"]], "Choose a stop for every position."],
      [[[COMERCIO, "3"], [SODRE, "4"]], "The first stop's travel time must be 0 minutes."],
      [[[COMERCIO, "0"], [SODRE, "4.5"]], "Travel times are whole minutes, 0 or more."],
      [[[COMERCIO, "0"], [SODRE, "9"], [SANTOS, "4"]], "Travel times may never decrease along the line."],
      [[[COMERCIO, "0"], [SODRE, "1441"]], "Travel times are at most 1440 minutes (24 hours)."],
      [[[COMERCIO, "0"], [COMERCIO, "4"]], "The same stop cannot appear twice in a row."],
    ];
    for (const [rows, message] of cases) {
      // Start each case from two positions.
      while (within(form).queryByLabelText("Position 3: stop")) {
        fireEvent.click(within(form).getByRole("button", { name: "Remove stop: Position 3" }));
      }
      fillStops(form, rows.length === 1 ? [...rows, ["", ""]] : rows);
      if (rows.length === 1) {
        fireEvent.click(within(form).getByRole("button", { name: "Remove stop: Position 2" }));
      }
      fireEvent.submit(formElement);
      expect(within(form).getByRole("alert")).toHaveTextContent(message);
      if (rows.length === 1) {
        fireEvent.click(within(form).getByRole("button", { name: "Add a stop" }));
      }
    }
    // Equal travel times are allowed: the rule is never decreasing, not increasing.
    while (within(form).queryByLabelText("Position 3: stop")) {
      fireEvent.click(within(form).getByRole("button", { name: "Remove stop: Position 3" }));
    }
    fillStops(form, [
      [COMERCIO, "0"],
      [SODRE, "1440"],
      [SANTOS, "1440"],
    ]);
    fireEvent.submit(formElement);
    await screen.findByText("Line created.");
    expect(adminCalls(fetchMock, "/api/v1/admin/lines", "POST")).toHaveLength(1);
  });

  it("test_fr_net_02_revisited_stop_needs_confirmation", async () => {
    const fetchMock = renderStaff("/staff/lines");
    const form = await lineForm();
    fireEvent.change(within(form).getByLabelText("Code"), { target: { value: "C1" } });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Circular" } });
    fillStops(form, [
      [COMERCIO, "0"],
      [SODRE, "4"],
      [COMERCIO, "9"],
    ]);
    fireEvent.click(within(form).getByRole("button", { name: "Create line" }));

    const confirm = within(form).getByRole("group", { name: "Stop visited again" });
    expect(confirm).toHaveTextContent("Praça do Comércio");
    expect(adminCalls(fetchMock, "/api/v1/admin/lines", "POST")).toHaveLength(0);

    fireEvent.click(within(confirm).getByRole("button", { name: "Save with the repeated stop" }));
    expect(await screen.findByText("Line created.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, "/api/v1/admin/lines", "POST")[0].body).toMatchObject({
      stops: [
        { stop_id: COMERCIO, travel_minutes: 0 },
        { stop_id: SODRE, travel_minutes: 4 },
        { stop_id: COMERCIO, travel_minutes: 9 },
      ],
    });
  });

  it("test_fr_net_02_line_code_taken_keeps_input", async () => {
    renderStaff(
      "/staff/lines",
      staffFetch(answers("POST", "/api/v1/admin/lines", () => errorResponse("LINE_CODE_TAKEN", 409)))
    );
    const form = await lineForm();
    fireEvent.change(within(form).getByLabelText("Code"), { target: { value: "3" } });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Again" } });
    fillStops(form, [
      [COMERCIO, "0"],
      [SODRE, "4"],
    ]);
    fireEvent.click(within(form).getByRole("button", { name: "Create line" }));

    expect(await screen.findByText(/Another line already uses this code/)).toBeInTheDocument();
    expect(within(form).getByLabelText("Code")).toHaveValue("3");
    expect(within(form).getByLabelText("Position 2: stop")).toHaveValue(SODRE);
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
  });

  it("test_fr_net_02_edit_line_keeps_code_read_only", async () => {
    const fetchMock = renderStaff("/staff/lines");
    const line3 = await item("staff-line", "Praça do Comércio - Alcântara");
    // A deactivated line is read-only.
    expect(within(await item("staff-line", "Belém")).queryAllByRole("button")).toHaveLength(0);

    fireEvent.click(
      within(line3).getByRole("button", { name: "Edit 3 Praça do Comércio - Alcântara" })
    );
    const edit = panelOf(line3);
    expect(within(edit).queryByLabelText("Code")).not.toBeInTheDocument();
    expect(edit).toHaveTextContent("(fixed at creation)");
    expect(within(edit).getByLabelText("Position 3: stop")).toHaveValue(SANTOS);
    fireEvent.change(within(edit).getByLabelText("Name"), { target: { value: "Comércio - Santos" } });
    fireEvent.click(within(edit).getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Line updated.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, `/api/v1/admin/lines/${LINE_3}`, "PATCH")[0].body).toEqual({
      name: "Comércio - Santos",
      stops: [
        { stop_id: COMERCIO, travel_minutes: 0 },
        { stop_id: SODRE, travel_minutes: 4 },
        { stop_id: SANTOS, travel_minutes: 9 },
      ],
    });
  });

  it("test_fr_net_02_line_in_use_stays_active", async () => {
    renderStaff(
      "/staff/lines",
      staffFetch(
        answers("POST", `/api/v1/admin/lines/${LINE_3}/deactivation`, () =>
          errorResponse("LINE_IN_USE", 422)
        )
      )
    );
    const line3 = await item("staff-line", "Praça do Comércio - Alcântara");
    const label = "Deactivate 3 Praça do Comércio - Alcântara";
    fireEvent.click(within(line3).getByRole("button", { name: label }));
    fireEvent.click(
      within(within(panelOf(line3)).getByRole("group", { name: label })).getByRole("button", {
        name: "Deactivate",
      })
    );

    expect(await screen.findByText(/Withdraw its schedules first/)).toBeInTheDocument();
    expect(await item("staff-line", "Praça do Comércio - Alcântara")).toHaveTextContent("Active");
  });

  // ---- Schedules ----

  async function scheduleForm() {
    await screen.findAllByRole("option", { name: "3 Praça do Comércio - Alcântara" });
    return region("New draft schedule");
  }

  function fillSchedule(form: HTMLElement, trips: Array<[string, string]>) {
    fireEvent.change(within(form).getAllByLabelText("Line")[0], { target: { value: LINE_3 } });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Line 3 Christmas" } });
    fireEvent.change(within(form).getByLabelText("Last day"), { target: { value: "2026-12-31" } });
    fireEvent.change(within(form).getByLabelText("Priority"), { target: { value: "1" } });
    trips.forEach(([departure, capacity], index) => {
      if (!within(form).queryByLabelText(`Trip ${index + 1}: Departure`)) {
        fireEvent.click(within(form).getByRole("button", { name: "Add a trip" }));
      }
      fireEvent.change(within(form).getByLabelText(`Trip ${index + 1}: Departure`), {
        target: { value: departure },
      });
      fireEvent.change(within(form).getByLabelText(`Trip ${index + 1}: Capacity`), {
        target: { value: capacity },
      });
    });
  }

  it("test_fr_net_03_staff_create_draft_schedule", async () => {
    const fetchMock = renderStaff("/staff/schedules");
    const form = await scheduleForm();
    // Only active lines take a new schedule (LINE_NOT_ACTIVE).
    expect(
      within(within(form).getAllByLabelText("Line")[0]).queryByRole("option", {
        name: "7 Praça do Comércio - Belém",
      })
    ).not.toBeInTheDocument();
    // The first day defaults to today in Lisbon, by the injected clock.
    expect(within(form).getByLabelText("First day")).toHaveValue("2026-12-07");

    fillSchedule(form, [
      ["23:54", "40"],
      ["07:15", "80"],
    ]);
    fireEvent.click(within(form).getByRole("checkbox", { name: "Fri" }));
    fireEvent.click(within(form).getByRole("checkbox", { name: "Sat" }));
    fireEvent.click(within(form).getByRole("button", { name: "Create draft" }));

    expect(await screen.findByRole("heading", { level: 2, name: /Line 3 weekdays, December/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe(`/staff/schedules/${DRAFT_ID}`);
    expect(adminCalls(fetchMock, "/api/v1/admin/schedules", "POST").map((c) => c.body)).toEqual([
      {
        line_id: LINE_3,
        name: "Line 3 Christmas",
        days_of_week: [1, 2, 3, 4, 6],
        valid_from: "2026-12-07",
        valid_to: "2026-12-31",
        priority: 1,
        trips: [
          { departure: "23:54", capacity: 40 },
          { departure: "07:15", capacity: 80 },
        ],
      },
    ]);
  });

  it("test_fr_net_04_schedule_rules_checked_before_sending", async () => {
    const fetchMock = renderStaff("/staff/schedules");
    const form = await scheduleForm();
    const formElement = within(form).getByRole("button", { name: "Create draft" }).closest("form")!;
    const submit = (message: string) => {
      fireEvent.submit(formElement);
      expect(within(form).getByRole("alert")).toHaveTextContent(message);
    };
    const set = (label: string, value: string) =>
      fireEvent.change(within(form).getByLabelText(label), { target: { value } });

    submit("Choose a line.");
    fillSchedule(form, [["07:15", "80"]]);
    for (const day of ["Mon", "Tue", "Wed", "Thu", "Fri"]) {
      fireEvent.click(within(form).getByRole("checkbox", { name: day }));
    }
    submit("Choose at least one day of the week.");
    fireEvent.click(within(form).getByRole("checkbox", { name: "Sun" }));
    set("Last day", "2026-12-06");
    submit("The last day cannot be before the first day.");
    // 2026-12-07 to 2027-12-08 is 367 service days.
    set("Last day", "2027-12-08");
    submit("A schedule spans at most 366 days.");
    set("Last day", "2026-12-31");
    set("Trip 1: Departure", "");
    submit("Every trip needs a departure from 00:00 to 23:59.");
    set("Trip 1: Departure", "07:15");
    set("Trip 1: Capacity", "0");
    submit("Every trip needs a capacity of at least 1.");
    fireEvent.click(within(form).getByRole("button", { name: "Remove trip: Trip 1" }));
    submit("Add at least one trip.");
    expect(adminCalls(fetchMock, "/api/v1/admin/schedules", "POST")).toHaveLength(0);

    // 2026-12-07 to 2027-12-07 is 366 service days, the most allowed.
    fireEvent.click(within(form).getByRole("button", { name: "Add a trip" }));
    set("Trip 1: Departure", "07:15");
    set("Trip 1: Capacity", "80");
    set("Last day", "2027-12-07");
    fireEvent.submit(formElement);
    await waitFor(() => expect(adminCalls(fetchMock, "/api/v1/admin/schedules", "POST")).toHaveLength(1));
  });

  it("test_fr_net_04_accepts_a_one_year_window_and_rejects_367_days", async () => {
    const fetchMock = renderStaff("/staff/schedules");
    const form = await scheduleForm();
    const formElement = within(form).getByRole("button", { name: "Create draft" }).closest("form")!;
    fillSchedule(form, [["07:15", "80"]]);
    expect(within(form).getByText("At most 366 days.")).toBeInTheDocument();
    const lastDay = (value: string) =>
      fireEvent.change(within(form).getByLabelText("Last day"), { target: { value } });

    // 2026-12-07 to 2027-12-08 is 367 service days: refused before sending.
    lastDay("2027-12-08");
    fireEvent.submit(formElement);
    expect(within(form).getByRole("alert")).toHaveTextContent("A schedule spans at most 366 days.");
    expect(adminCalls(fetchMock, "/api/v1/admin/schedules", "POST")).toHaveLength(0);

    // A year from 2026-12-07 is 366 service days, which 2028's leap day also needs: sent.
    lastDay("2027-12-07");
    fireEvent.submit(formElement);
    await waitFor(() => expect(adminCalls(fetchMock, "/api/v1/admin/schedules", "POST")).toHaveLength(1));
    const [{ body }] = adminCalls(fetchMock, "/api/v1/admin/schedules", "POST");
    expect(body).toMatchObject({
      valid_from: "2026-12-07",
      valid_to: "2027-12-07",
    });
  });

  it("test_nfr_dat_03_schedule_stop_time_past_midnight", async () => {
    renderStaff(`/staff/schedules/${DRAFT_ID}`);
    const table = await screen.findByRole("table");
    await within(table).findByRole("columnheader", { name: "Santos" });

    const rows = within(table)
      .getAllByRole("row")
      .slice(1)
      .map((row) => row.textContent);
    // Ordered by departure; 24:03 is 00:03 on the next day.
    expect(rows).toEqual(["07:158007:1507:1907:24", "23:544023:5423:5800:03 (next day)"]);
  });

  it("test_fr_net_04_publish_conflict_keeps_draft", async () => {
    renderStaff(
      `/staff/schedules/${DRAFT_ID}`,
      staffFetch(
        answers("POST", `${SCHEDULE_PATH}/publication`, () => errorResponse("SCHEDULE_CONFLICT", 409))
      )
    );
    fireEvent.click(await screen.findByRole("button", { name: "Publish" }));
    const confirm = screen.getByRole("group", { name: "Publish" });
    expect(confirm).toHaveTextContent("Trips are generated for the next 7 days");
    fireEvent.click(within(confirm).getByRole("button", { name: "Publish" }));

    expect(await screen.findByText(/shares a day/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: /Line 3/ })).toHaveTextContent("Draft");
    // A conflict is core's answer, not a failure to retry.
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
  });

  it("test_fr_net_03_publication_confirmation_states_the_rolling_window", async () => {
    renderStaff(`/staff/schedules/${DRAFT_ID}`, staffFetch());
    fireEvent.click(await screen.findByRole("button", { name: "Publish" }));

    // ADR-017: publication stores the next 7 days; later days follow day by day.
    expect(screen.getByRole("group", { name: "Publish" })).toHaveTextContent(
      "Publish this schedule? Trips are generated for the next 7 days, then day by day as each day " +
        "comes within 7 days, and passengers see them. Later days show as planned trips. " +
        "Departures already past at publishing get no trip."
    );
    expect(screen.getByRole("group", { name: "Publish" })).not.toHaveTextContent("last day");
  });

  it("test_fr_net_04_withdraw_schedule", async () => {
    let status = "published";
    const path = `/api/v1/admin/schedules/${PUBLISHED_ID}`;
    const fetchMock = renderStaff(
      `/staff/schedules/${PUBLISHED_ID}`,
      staffFetch((url, init) => {
        if (url.pathname === path) {
          return json({ ...DRAFT_DETAIL, schedule_id: PUBLISHED_ID, status });
        }
        if (url.pathname === `${path}/withdrawal` && init?.method === "POST") {
          status = "withdrawn";
          return json({ ...DRAFT_DETAIL, schedule_id: PUBLISHED_ID, status, trips: undefined });
        }
        return undefined;
      })
    );
    await screen.findByRole("button", { name: "Withdraw" });
    expect(screen.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    const confirm = screen.getByRole("group", { name: "Withdraw" });
    expect(confirm).toHaveTextContent("cannot be published again");
    fireEvent.click(within(confirm).getByRole("button", { name: "Withdraw" }));

    expect(await screen.findByText("Schedule withdrawn.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: /Line 3/ })).toHaveTextContent("Withdrawn"));
    expect(screen.queryByRole("button", { name: "Withdraw" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();
    expect(adminCalls(fetchMock, `${path}/withdrawal`)).toHaveLength(1);
  });

  // ---- Trips and capacity ----

  async function openTrips(fetchMock?: StaffFetch, day?: string) {
    const mock = renderStaff("/staff/trips", fetchMock);
    const select = await screen.findByLabelText("Line");
    await within(select).findByRole("option", { name: "3 Praça do Comércio - Alcântara" });
    fireEvent.change(select, { target: { value: LINE_3 } });
    if (day) {
      fireEvent.change(screen.getByLabelText("Service day"), { target: { value: day } });
    }
    return mock;
  }

  const tripsRead = (fetchMock: StaffFetch) => gets(fetchMock, "/api/v1/trips");

  it("test_fr_occ_01_staff_change_capacity_of_trip_to_come", async () => {
    const fetchMock = await openTrips();
    const trip = await item("staff-trip", "18:30");
    fireEvent.change(within(trip).getByLabelText("New capacity: Trip at 18:30"), {
      target: { value: "100" },
    });
    fireEvent.click(within(trip).getByRole("button", { name: "Save capacity" }));

    expect(await screen.findByText("Capacity changed.")).toBeInTheDocument();
    expect(
      adminCalls(fetchMock, `/api/v1/admin/trips/${TRIP_TO_COME}/capacity`, "PUT").map((c) => c.body)
    ).toEqual([{ capacity: 100 }]);
    await waitFor(() => expect(tripsRead(fetchMock)).toBe(2));
  });

  it("test_fr_occ_01_trips_searched_by_departure_time", async () => {
    // No line chosen, no list and no search; then the trips are found by their departure time (TD-014).
    renderStaff("/staff/trips");
    expect(screen.queryByRole("searchbox", { name: "Search trips by departure time" })).not.toBeInTheDocument();
    cleanup();
    await openTrips();
    await item("staff-trip", "18:30");
    const before = screen.getAllByTestId("staff-trip").length;
    expect(before).toBeGreaterThan(1);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search trips by departure time" }), {
      target: { value: "18:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("staff-trip").every((trip) => trip.textContent?.includes("18:30"))).toBe(true);
    expect(screen.getAllByTestId("staff-trip").length).toBeLessThan(before);
  });

  it("test_fr_occ_01_started_or_cancelled_trip_read_only", async () => {
    await openTrips();
    // 07:15 started before NOW (10:00); the 19:30 trip is cancelled.
    for (const time of ["07:15", "19:30"]) {
      const trip = await item("staff-trip", time);
      expect(trip).toHaveTextContent("No longer editable");
      expect(within(trip).queryByRole("spinbutton")).not.toBeInTheDocument();
    }
    expect(await item("staff-trip", "19:30")).toHaveTextContent("Cancelled");
  });

  it("test_fr_occ_01_trip_started_meanwhile_reloads", async () => {
    const fetchMock = await openTrips(
      staffFetch(
        answers("PUT", `/api/v1/admin/trips/${TRIP_TO_COME}/capacity`, () =>
          errorResponse("TRIP_STATE_INVALID", 422)
        )
      )
    );
    const trip = await item("staff-trip", "18:30");
    fireEvent.change(within(trip).getByLabelText("New capacity: Trip at 18:30"), {
      target: { value: "100" },
    });
    fireEvent.click(within(trip).getByRole("button", { name: "Save capacity" }));

    expect(await screen.findByText(/This trip can no longer be changed/)).toBeInTheDocument();
    await waitFor(() => expect(tripsRead(fetchMock)).toBe(2));
  });

  it("test_nfr_dat_03_trip_times_on_dst_day", async () => {
    await openTrips(undefined, "2027-03-28");
    // 00:30Z is 00:30 WET; 09:00Z is 10:00 WEST, after the clocks change at 01:00Z.
    const trips = await screen.findAllByTestId("staff-trip");
    expect(trips.map((trip) => trip.querySelector("th")?.textContent)).toEqual(["00:30", "10:00"]);
    expect(trips.map((trip) => trip.querySelector(".status-tag")?.textContent)).toEqual(["Scheduled", "Scheduled"]);
  });

  // ---- Unconfirmed writes and conflicts (TD-002) ----

  it("test_nfr_com_05_unconfirmed_write_reports_and_reloads", async () => {
    const deactivation = `/api/v1/admin/stops/${SANTOS}/deactivation`;
    const fetchMock = renderStaff(
      "/staff/stops",
      staffFetch(answers("POST", deactivation, () => errorResponse("DEPENDENCY_UNAVAILABLE", 503)))
    );
    const santos = await item("staff-stop", "Santos");
    fireEvent.click(within(santos).getByRole("button", { name: "Deactivate Santos" }));
    fireEvent.click(
      within(within(panelOf(santos)).getByRole("group")).getByRole("button", { name: "Deactivate" })
    );

    const alert = await screen.findByText(/The change was not confirmed/);
    expect(alert).toHaveTextContent("cid-error");
    expect(adminCalls(fetchMock, deactivation)).toHaveLength(1);
    await waitFor(() => expect(gets(fetchMock, "/api/v1/admin/stops")).toBe(2));

    // Only staff send it again; a deactivation is idempotent in core.
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    expect(await screen.findByText("Stop deactivated.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, deactivation)).toHaveLength(2);
  });

  it("test_nfr_com_06_concurrent_change_offers_retry", async () => {
    const path = `/api/v1/admin/lines/${LINE_3}`;
    const fetchMock = renderStaff(
      "/staff/lines",
      staffFetch(answers("PATCH", path, () => errorResponse("CONCURRENT_CHANGE", 409)))
    );
    const line3 = await item("staff-line", "Praça do Comércio - Alcântara");
    fireEvent.click(
      within(line3).getByRole("button", { name: "Edit 3 Praça do Comércio - Alcântara" })
    );
    fireEvent.change(within(panelOf(line3)).getByLabelText("Name"), { target: { value: "Renamed" } });
    fireEvent.click(within(panelOf(line3)).getByRole("button", { name: "Save" }));

    expect(await screen.findByText(/Nothing was changed; send it again/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    expect(await screen.findByText("Line updated.")).toBeInTheDocument();
    expect(adminCalls(fetchMock, path, "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ name: "Renamed" }),
      expect.objectContaining({ name: "Renamed" }),
    ]);
  });

  it("test_nfr_com_06_unconfirmed_create_not_resent", async () => {
    const fetchMock = renderStaff(
      "/staff/stops",
      staffFetch((url, init) => {
        if (url.pathname === "/api/v1/admin/stops" && init?.method === "POST") {
          throw new TypeError("Failed to fetch");
        }
        return undefined;
      })
    );
    await item("staff-stop", "Santos");
    const create = region("New stop");
    fireEvent.change(within(create).getByLabelText("Name"), { target: { value: "Belém Novo" } });
    fireEvent.change(within(create).getByLabelText("Latitude"), { target: { value: "38.69" } });
    fireEvent.change(within(create).getByLabelText("Longitude"), { target: { value: "-9.2" } });
    fireEvent.click(within(create).getByRole("button", { name: "Create stop" }));

    expect(await screen.findByText(/check whether it is there before creating it again/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
    await waitFor(() => expect(gets(fetchMock, "/api/v1/admin/stops")).toBe(2));
    expect(adminCalls(fetchMock, "/api/v1/admin/stops", "POST")).toHaveLength(1);
    // The input stays, so staff can create it once they have checked the list.
    expect(within(create).getByLabelText("Name")).toHaveValue("Belém Novo");
  });
});
