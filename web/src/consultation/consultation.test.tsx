import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { periodInstants, startsWithin } from "./DisruptionsPage";
import { createServiceClients } from "../api/services";
import { I18nProvider } from "../i18n";
import {
  ALCANTARA,
  clock,
  COMERCIO,
  DISRUPTIONS,
  errorResponse,
  json,
  LINE_3,
  LINE_7,
  LINES,
  networkFetch,
  SANTOS,
  SODRE,
  TIMETABLE,
  TRIP_CANCELLED,
  TRIP_DELAYED,
  TRIPS,
} from "../test/networkFixtures";

type FetchMock = ReturnType<typeof networkFetch>;

function renderAt(path: string, fetchMock: FetchMock = networkFetch()) {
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

function apiCalls(fetchMock: FetchMock, pathname?: string) {
  return fetchMock.mock.calls
    .map(([url, init]) => ({ url: new URL(String(url)), init }))
    .filter(({ url }) => url.pathname.startsWith("/api/v1/"))
    .filter(({ url }) => !pathname || url.pathname === pathname);
}

/** The list that follows a section heading. */
function listAfter(headingName: string): HTMLElement {
  const list = screen.getByRole("heading", { name: headingName }).nextElementSibling;
  if (!(list instanceof HTMLElement)) {
    throw new Error(`No list after ${headingName}`);
  }
  return list;
}

function rowContaining(text: string): HTMLElement {
  const row = screen.getAllByRole("row").find((r) => r.textContent?.includes(text));
  if (!row) {
    throw new Error(`No row with ${text}`);
  }
  return row;
}

describe("Network and disruption consultation", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_inf_01_lists_lines_without_sign_in", async () => {
    const fetchMock = renderAt("/lines");

    const line3 = await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" });
    expect(line3).toHaveAttribute("href", `/lines/${LINE_3}`);
    expect(screen.getByRole("link", { name: "Praça do Comércio - Santos" })).toBeInTheDocument();

    // FR-INF-09: no session exists and no consultation call carries a token.
    const calls = apiCalls(fetchMock);
    expect(calls.length).toBeGreaterThan(0);
    for (const { init } of calls) {
      expect((init?.headers as Record<string, string>).Authorization).toBeUndefined();
    }
  });

  it("test_fr_inf_01_lines_and_stops_tabs", async () => {
    const fetchMock = renderAt("/lines");
    // Lines and stops are two tabs; the stop list loads only on its own tab (TD-010).
    const tabs = screen.getByRole("navigation", { name: "Lines or stops" });
    const primary = () =>
      within(screen.getByRole("navigation", { name: "Primary navigation" })).getByRole("link", {
        name: "Lines & Stops",
      });
    expect(within(tabs).getByRole("link", { name: "Lines" })).toHaveAttribute("aria-current", "page");
    expect(primary()).toHaveAttribute("aria-current", "page");
    await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" });
    expect(screen.queryByRole("searchbox", { name: "Search stops by name" })).not.toBeInTheDocument();
    expect(apiCalls(fetchMock, "/api/v1/stops")).toHaveLength(0);

    fireEvent.click(within(tabs).getByRole("link", { name: "Stops" }));
    expect(window.location.pathname).toBe("/stops");
    const stopTabs = screen.getByRole("navigation", { name: "Lines or stops" });
    expect(within(stopTabs).getByRole("link", { name: "Stops" })).toHaveAttribute("aria-current", "page");
    expect(within(stopTabs).getByRole("link", { name: "Lines" })).not.toHaveAttribute("aria-current");
    // The primary navigation keeps Lines & Stops highlighted on the Stops tab.
    expect(primary()).toHaveAttribute("aria-current", "true");
    expect(primary()).toHaveClass("nav-link--active");
    expect(screen.getByRole("searchbox", { name: "Search stops by name" })).toBeInTheDocument();
    await screen.findByRole("link", { name: "Santos" });
    expect(screen.queryByRole("link", { name: "Praça do Comércio - Alcântara" })).not.toBeInTheDocument();
  });

  it("test_fr_inf_01_lines_table_with_headings_and_search", async () => {
    renderAt("/lines");
    await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" });

    // A table: the code is the row's header, the line's link and its disruptions line up under their headings.
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Code",
      "Line",
      "Disruptions",
    ]);
    const line3 = screen.getByRole("link", { name: "Praça do Comércio - Alcântara" }).closest("tr") as HTMLElement;
    expect(within(line3).getByRole("rowheader")).toHaveTextContent("3");
    expect(within(line3).getAllByRole("cell")[0]).toContainElement(
      screen.getByRole("link", { name: "Praça do Comércio - Alcântara" })
    );
    // The disruptions have their own screen in the primary navigation, not a link here.
    expect(screen.queryByRole("link", { name: "See all disruptions" })).not.toBeInTheDocument();

    // The search runs on submit, by code or name, ignoring case and accents, in the browser (TD-014).
    const box = screen.getByRole("searchbox", { name: "Search lines by code or name" });
    expect(box.closest("form")).toHaveClass("search-form--sticky");
    fireEvent.change(box, { target: { value: "praca santos" } });
    expect(screen.getByRole("link", { name: "Praça do Comércio - Alcântara" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.queryByRole("link", { name: "Praça do Comércio - Alcântara" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Praça do Comércio - Santos" })).toBeInTheDocument();

    fireEvent.change(box, { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("link", { name: "Praça do Comércio - Alcântara" })).toBeInTheDocument();

    fireEvent.change(box, { target: { value: "nowhere" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Nothing matches your search.");

    fireEvent.change(box, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(3);
  });

  it("test_fr_inf_03_search_stops_and_lines_serving_stop", async () => {
    const fetchMock = renderAt("/stops");
    await screen.findByRole("link", { name: "Santos" });

    fireEvent.change(screen.getByRole("searchbox", { name: "Search stops by name" }), {
      target: { value: " sodr " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Santos" })).not.toBeInTheDocument()
    );
    expect(apiCalls(fetchMock, "/api/v1/stops").at(-1)?.url.searchParams.get("name")).toBe("sodr");

    fireEvent.click(screen.getByRole("link", { name: "Cais do Sodré" }));
    expect(
      await screen.findByRole("heading", { level: 2, name: "Cais do Sodré" })
    ).toBeInTheDocument();
    const serving = await waitFor(() => {
      const links = within(listAfter("Lines serving this stop")).getAllByRole("link");
      expect(links).toHaveLength(2);
      return links;
    });
    expect(serving.map((l) => l.getAttribute("href"))).toEqual([
      `/lines/${LINE_3}`,
      `/lines/${LINE_7}`,
    ]);
  });

  it("test_fr_inf_02_line_shows_ordered_stop_sequence", async () => {
    renderAt(`/lines/${LINE_3}`);
    await screen.findByRole("heading", { level: 2, name: /Praça do Comércio - Alcântara/ });

    await waitFor(() =>
      expect(
        within(listAfter("Stops in order"))
          .getAllByRole("link")
          .map((l) => l.textContent)
      ).toEqual(["Praça do Comércio", "Cais do Sodré", "Santos", "Alcântara"])
    );
  });

  it("test_fr_inf_02_unknown_line_shows_not_found", async () => {
    renderAt("/lines/00000000-0000-4000-8000-000000000000");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This line, stop or trip does not exist.");
    expect(within(alert).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("test_fr_inf_03_malformed_stop_id_shows_not_found", async () => {
    renderAt(
      "/stops/not-a-uuid",
      networkFetch((url) =>
        url.pathname === "/api/v1/stops/not-a-uuid"
          ? errorResponse("VALIDATION_ERROR", 400)
          : undefined
      )
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This line, stop or trip does not exist."
    );
  });

  it("test_fr_inf_04_timetable_for_selected_date", async () => {
    const fetchMock = renderAt(`/lines/${LINE_3}`);

    await waitFor(() => expect(rowContaining("Praça do Comércio")).toHaveTextContent("07:15"));
    // The default date is today in Lisbon, taken from the injected clock.
    expect(
      apiCalls(fetchMock, `/api/v1/lines/${LINE_3}/timetable`)[0].url.searchParams.get("date")
    ).toBe("2026-12-07");
    // NFR-DAT-03: 24:35 in the schedule is 00:35 on the next day.
    expect(rowContaining("Cais do Sodré")).toHaveTextContent("00:35 (next day)");
    // FR-INF-07: disruptions covering the line and date are shown with the schedule.
    expect(screen.getByRole("list", { name: "Disruption notices" })).toHaveTextContent(
      "Santos is not served because of road works"
    );

    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2026-12-08" } });

    await waitFor(() =>
      expect(
        apiCalls(fetchMock, `/api/v1/lines/${LINE_3}/timetable`)
          .at(-1)
          ?.url.searchParams.get("date")
      ).toBe("2026-12-08")
    );
    expect(
      apiCalls(fetchMock, "/api/v1/trips").at(-1)?.url.searchParams.get("service_day_from")
    ).toBe("2026-12-08");
  });

  it("test_fr_inf_05_trip_expected_time_at_each_stop", async () => {
    renderAt(`/trips/${TRIP_DELAYED}`);

    await screen.findByRole("heading", { level: 2, name: /Trip 07:15/ });
    await waitFor(() => expect(rowContaining("Cais do Sodré")).toBeInTheDocument());
    const cells = within(rowContaining("Cais do Sodré")).getAllByRole("cell");
    expect(cells.map((c) => c.textContent)).toEqual(["07:22", "07:32"]);
    expect(within(rowContaining("Alcântara")).getAllByRole("cell")[1]).toHaveTextContent("07:45");
    expect(screen.getByText("Delayed 10 min")).toBeInTheDocument();
  });

  it("test_fr_inf_07_cancelled_and_diverted_trips_shown", async () => {
    renderAt(`/trips/${TRIP_DELAYED}`);
    await waitFor(() =>
      expect(rowContaining("Santos")).toHaveTextContent("Not served · use Cais do Sodré")
    );
    expect(screen.getByText("Diverted")).toBeInTheDocument();
  });

  it("test_fr_inf_07_cancelled_trip_has_no_expected_times", async () => {
    renderAt(`/trips/${TRIP_CANCELLED}`);
    await screen.findByText("Cancelled");
    await waitFor(() => expect(rowContaining("Cais do Sodré")).toBeInTheDocument());
    expect(within(rowContaining("Cais do Sodré")).getAllByRole("cell")[1]).toHaveTextContent("—");
  });

  it("test_fr_inf_06_next_departures_at_stop", async () => {
    const fetchMock = renderAt(`/stops/${SODRE}`);
    await screen.findByRole("heading", { level: 2, name: "Cais do Sodré" });

    const items = await waitFor(() => {
      const section = screen.getByRole("heading", { name: "Next departures" }).closest("section");
      const found = within(section as HTMLElement).getAllByRole("listitem");
      expect(found).toHaveLength(3);
      return found;
    });
    expect(items[0]).toHaveTextContent("3 10:05");
    expect(items[0]).toHaveTextContent("Cancelled");
    expect(items[1]).toHaveTextContent("3 10:22");
    expect(items[1]).toHaveTextContent("Scheduled 10:12");
    expect(items[2]).toHaveTextContent("7 10:30");
    expect(
      apiCalls(fetchMock, `/api/v1/stops/${SODRE}/departures`)[0].url.searchParams.get("limit")
    ).toBe("10");

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() =>
      expect(apiCalls(fetchMock, `/api/v1/stops/${SODRE}/departures`)).toHaveLength(2)
    );
  });

  it("test_fr_inf_07_stop_planned_note_without_line_data", async () => {
    // Without the lines, a stop shows only its own disruptions: Santos's planned diversion.
    renderAt(
      "/stops",
      networkFetch((url) =>
        url.pathname === "/api/v1/lines" ? errorResponse("DEPENDENCY_UNAVAILABLE", 503) : undefined
      )
    );
    const santos = (await screen.findByRole("link", { name: "Santos" })).closest("tr") as HTMLElement;
    await waitFor(() =>
      expect(within(santos).getByTestId("disruption-badge")).toHaveTextContent(/^Planned: Diverted$/)
    );
    const alcantara = screen.getByRole("link", { name: "Alcântara" }).closest("tr") as HTMLElement;
    expect(within(alcantara).queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });

  it("test_fr_inf_08_disruptions_searched_by_words", async () => {
    renderAt("/disruptions");
    await waitFor(() => expect(screen.getAllByTestId("disruption-summary")).toHaveLength(2));
    // By type or description, ignoring case and accents, on top of the line and stop filters (TD-014).
    const box = screen.getByRole("searchbox", { name: "Search disruptions" });
    expect(box.closest("form")).toHaveClass("disruption-search");
    fireEvent.change(box, { target: { value: "road works" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("disruption-summary")).toHaveLength(1);
    expect(screen.getByTestId("disruption-summary")).toHaveTextContent(DISRUPTIONS[0].description);
    fireEvent.change(box, { target: { value: "delay" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByTestId("disruption-summary")).toHaveTextContent(DISRUPTIONS[1].description);
    fireEvent.change(box, { target: { value: "no such disruption" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.queryAllByTestId("disruption-summary")).toHaveLength(0);
    expect(screen.getByText("Nothing matches your search.")).toBeInTheDocument();
  });

  it("test_fr_inf_08_disruptions_filtered_by_time_window", async () => {
    renderAt("/disruptions");
    await waitFor(() => expect(screen.getAllByTestId("disruption-summary")).toHaveLength(2));
    const fromDay = screen.getByLabelText("From (day)");
    const fromTime = screen.getByLabelText("From time (optional)");
    const toDay = screen.getByLabelText("To (day)");
    const toTime = screen.getByLabelText("To time (optional)");
    const form = fromDay.closest("form") as HTMLFormElement;
    // Date and time inputs, so the browser offers its calendar; a time waits for its day.
    expect(fromDay).toHaveAttribute("type", "date");
    expect(fromTime).toHaveAttribute("type", "time");
    expect(fromTime).toBeDisabled();
    const shown = () => screen.queryAllByTestId("disruption-summary").map((d) => d.textContent);
    const set = (input: HTMLElement, value: string) => fireEvent.change(input, { target: { value } });

    // The delay started on 7 December at 07:15 (Lisbon is UTC in December); the diversion starts on the 8th.
    // A day alone is enough, and nothing applies before Search or Enter, which submits the form.
    set(fromDay, "2026-12-08");
    expect(shown()).toHaveLength(2);
    fireEvent.submit(form);
    expect(shown()).toEqual([expect.stringContaining(DISRUPTIONS[0].description)]);
    // To a day alone keeps what starts by its end.
    set(fromDay, "");
    set(toDay, "2026-12-07");
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(shown()).toEqual([expect.stringContaining(DISRUPTIONS[1].description)]);
    // A time narrows the day; the edges count.
    set(toTime, "07:14");
    fireEvent.submit(form);
    expect(screen.getByRole("status")).toHaveTextContent("Nothing matches your search.");
    set(toTime, "07:15");
    fireEvent.submit(form);
    expect(shown()).toHaveLength(1);
    // From keeps what starts from then on: the delay, which began at 07:15 and ran to 07:45, is left out at 07:16.
    set(toDay, "");
    set(fromDay, "2026-12-07");
    set(fromTime, "07:16");
    fireEvent.submit(form);
    expect(shown()).toEqual([expect.stringContaining(DISRUPTIONS[0].description)]);
    // The words and the period apply together.
    fireEvent.change(screen.getByRole("searchbox", { name: "Search disruptions" }), { target: { value: "delay" } });
    fireEvent.submit(form);
    expect(screen.getByRole("status")).toHaveTextContent("Nothing matches your search.");
    // An end before the start filters nothing by time, and says so.
    fireEvent.change(screen.getByRole("searchbox", { name: "Search disruptions" }), { target: { value: "" } });
    set(toDay, "2026-12-06");
    fireEvent.submit(form);
    expect(screen.getByRole("status")).toHaveTextContent("The end of the period is before its start");
    expect(shown()).toHaveLength(2);
  });

  it("test_fr_inf_08_period_from_days_and_optional_times", () => {
    expect(periodInstants("", "09:00", "", "")).toEqual({ fromAt: null, toAt: null });
    expect(periodInstants("2026-12-11", "", "2026-12-11", "")).toEqual({
      fromAt: "2026-12-11T00:00:00Z",
      toAt: "2026-12-11T23:59:59.999Z",
    });
    // Summer time: Lisbon is UTC+1.
    expect(periodInstants("2026-07-01", "08:30", "2026-07-01", "")).toEqual({
      fromAt: "2026-07-01T07:30:00Z",
      toAt: "2026-07-01T22:59:59.999Z",
    });
  });

  it("test_fr_inf_08_period_keeps_disruptions_starting_in_it", () => {
    const d = { ...DISRUPTIONS[1], starts_at: "2026-12-07T07:15:00Z", ends_at: null };
    expect(startsWithin(d, null, null)).toBe(true);
    expect(startsWithin(d, "2026-12-07T07:15:00Z", "2026-12-07T07:15:00Z")).toBe(true);
    // Still in effect is not enough: it must start in the period.
    expect(startsWithin(d, "2026-12-07T07:15:01Z", null)).toBe(false);
    expect(startsWithin(d, null, "2026-12-07T07:14:59Z")).toBe(false);
  });

  it("test_fr_inf_08_disruptions_filtered_by_line_and_stop", async () => {
    const resolved = {
      ...DISRUPTIONS[1],
      disruption_id: "11111111-2222-4333-8444-555555555555",
      status: "resolved",
      description: "Resolved yesterday.",
    };
    const fetchMock = renderAt(
      "/disruptions",
      networkFetch((url) =>
        url.pathname === "/api/v1/disruptions" && !url.search
          ? json({ items: [...DISRUPTIONS, resolved] })
          : undefined
      )
    );

    await waitFor(() => expect(screen.getAllByTestId("disruption-summary")).toHaveLength(2));
    expect(screen.queryByText("Resolved yesterday.")).not.toBeInTheDocument();

    await screen.findByRole("option", { name: "7 Praça do Comércio - Santos" });
    fireEvent.change(screen.getByRole("combobox", { name: "Line" }), { target: { value: LINE_7 } });
    expect(await screen.findByText("No active or upcoming disruptions.")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Line" }), { target: { value: LINE_3 } });
    await screen.findByRole("option", { name: "Santos" });
    fireEvent.change(screen.getByRole("combobox", { name: "Stop" }), { target: { value: SANTOS } });

    await waitFor(() => expect(screen.getAllByTestId("disruption-summary")).toHaveLength(1));
    expect(screen.getByTestId("disruption-summary")).toHaveTextContent("Diversion · Upcoming");
    const last = apiCalls(fetchMock, "/api/v1/disruptions").at(-1)?.url.searchParams;
    expect(last?.get("line_id")).toBe(LINE_3);
    expect(last?.get("stop_id")).toBe(SANTOS);
  });

  it("test_nfr_usa_02_affected_lines_stops_and_trips_highlighted", async () => {
    renderAt("/lines");

    const line3 = (await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" }))
      .closest("tr") as HTMLElement;
    // In the tables the Disruptions heading says what the note is: an active one says what happens to the line,
    // "Diverted" rather than "Diversion", and a planned one starts with "Planned:" (TD-010).
    await waitFor(() =>
      expect(within(line3).getByTestId("disruption-badge")).toHaveTextContent(/^Diverted, Delayed$/)
    );
    const line7 = screen.getByRole("link", { name: "Praça do Comércio - Santos" }).closest("tr");
    expect(within(line7 as HTMLElement).queryByTestId("disruption-badge")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Stops" }));
    const stopTable = await screen.findByRole("table");
    expect(within(stopTable).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Stop", "Disruptions"]);
    const santos = (await screen.findByRole("link", { name: "Santos" })).closest("tr") as HTMLElement;
    expect(within(santos).getByRole("rowheader")).toContainElement(screen.getByRole("link", { name: "Santos" }));
    // A stop carries its own disruptions and those of the lines serving it: Santos its planned diversion and line 3's
    // active delay, so the note is active; Alcântara, named by no disruption, gets line 3's.
    expect(within(santos).getByTestId("disruption-badge")).toHaveTextContent(/^Diverted, Delayed$/);
    const alcantara = screen.getByRole("link", { name: "Alcântara" }).closest("tr") as HTMLElement;
    expect(within(alcantara).getByTestId("disruption-badge")).toHaveTextContent(/^Diverted, Delayed$/);

    fireEvent.click(screen.getByRole("link", { name: "Lines" }));
    fireEvent.click(await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" }));
    const tripLink = await screen.findByRole("link", { name: "07:15" });
    expect(within(tripLink.closest("li") as HTMLElement).getByTestId("disruption-badge")).toHaveTextContent(
      "Disruption: Delay"
    );
  });

  it("test_nfr_com_05_core_unavailable_shows_retry_with_correlation_id", async () => {
    let failing = true;
    const fetchMock = renderAt(
      "/lines",
      networkFetch((url) =>
        failing && url.pathname === "/api/v1/lines"
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-503")
          : undefined
      )
    );

    const alert = await screen.findByText(
      "Network information is temporarily unavailable. (Correlation ID: cid-503)"
    );
    // The client retried the GET once before giving up (NFR-COM-05).
    expect(apiCalls(fetchMock, "/api/v1/lines")).toHaveLength(2);

    failing = false;
    fireEvent.click(within(alert.closest("[role=alert]") as HTMLElement).getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("link", { name: "Praça do Comércio - Alcântara" })
    ).toBeInTheDocument();
  });

  it("test_fr_inf_07_disruptions_unavailable_keeps_consultation_working", async () => {
    renderAt(
      "/lines",
      networkFetch((url) =>
        url.pathname === "/api/v1/disruptions"
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503)
          : undefined
      )
    );

    expect(
      await screen.findByText(
        "Disruption information is temporarily unavailable, so affected items may not be marked."
      )
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Praça do Comércio - Alcântara" })
    ).toBeInTheDocument();
    expect(screen.queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });

  it("test_nfr_usa_02_trip_stops_line_and_schedule_highlighted", async () => {
    renderAt(
      `/trips/${TRIP_DELAYED}`,
      networkFetch((url) =>
        url.pathname === `/api/v1/lines/${LINE_3}/timetable`
          ? json({
              ...TIMETABLE,
              trips: [
                {
                  ...TIMETABLE.trips[0],
                  stop_times: [...TIMETABLE.trips[0].stop_times, { sequence: 3, stop_id: SANTOS, local_time: "07:28" }],
                },
              ],
            })
          : undefined
      )
    );

    const lineLink = await screen.findByRole("link", { name: "Line 3" });
    await waitFor(() =>
      expect(within(lineLink.closest("p") as HTMLElement).getByTestId("disruption-badge")).toHaveTextContent(
        "Disruption: Diversion, Delay"
      )
    );
    expect(within(rowContaining("Santos")).getByTestId("disruption-badge")).toHaveTextContent(
      "Planned disruption: Diversion"
    );
    expect(within(rowContaining("Alcântara")).queryByTestId("disruption-badge")).not.toBeInTheDocument();

    fireEvent.click(lineLink);
    await waitFor(() => expect(rowContaining("07:28")).toHaveTextContent("Santos"));
    expect(within(rowContaining("07:28")).getByTestId("disruption-badge")).toHaveTextContent(
      "Planned disruption: Diversion"
    );
    expect(within(rowContaining("07:15")).queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });

  it("test_nfr_usa_02_departures_highlight_affected_lines", async () => {
    renderAt(`/stops/${SODRE}`);

    const items = await waitFor(() => {
      const section = screen.getByRole("heading", { name: "Next departures" }).closest("section");
      const found = within(section as HTMLElement).getAllByRole("listitem");
      expect(found[2]).toHaveTextContent("7 10:30");
      return found;
    });
    await waitFor(() =>
      expect(within(items[0]).getByTestId("disruption-badge")).toHaveTextContent("Disruption:")
    );
    expect(within(items[1]).getByTestId("disruption-badge")).toHaveTextContent("Delay");
    expect(within(items[2]).queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });

  it("test_fr_inf_05_trip_list_shows_scheduled_departure_and_no_expected_for_cancelled", async () => {
    const [delayed, cancelled] = TRIPS;
    const late = (trip: (typeof TRIPS)[number], expectedAt: string) => ({
      ...trip,
      stops: trip.stops.map((stop, index) => (index === 0 ? { ...stop, expected_at: expectedAt } : stop)),
    });
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === "/api/v1/trips"
          ? json({
              items: [late(delayed, "2026-12-07T07:25:00Z"), late(cancelled, "2026-12-07T06:55:00Z")],
              next_cursor: null,
            })
          : undefined
      )
    );

    const items = await waitFor(() => {
      const found = within(listAfter("Trips on this date")).getAllByRole("listitem");
      expect(found).toHaveLength(2);
      return found;
    });
    // Ordered and labelled by the planned departure from the first stop.
    expect(within(items[0]).getByRole("link")).toHaveTextContent("06:45");
    expect(items[0]).toHaveTextContent("Cancelled");
    expect(items[0]).not.toHaveTextContent("Expected");
    expect(within(items[1]).getByRole("link")).toHaveTextContent("07:15");
    expect(items[1]).toHaveTextContent("Expected 07:25");
  });

  it("test_fr_inf_05_shows_projected_trips_of_a_later_date_without_a_link", async () => {
    const [delayed] = TRIPS;
    const projected = {
      projected: true,
      line_id: LINE_3,
      schedule_id: delayed.schedule_id,
      schedule_trip_id: "5d0b7a51-3a43-4d59-9a0e-1f0f2a8c1b77",
      service_day: "2026-12-24",
      status: "scheduled",
      capacity: 80,
      stops: [
        { sequence: 1, stop_id: COMERCIO, local_time: "23:30", scheduled_at: "2026-12-24T23:30:00Z",
          expected_at: "2026-12-24T23:30:00Z", not_served: false, alternative_stop_id: null },
        { sequence: 3, stop_id: SANTOS, local_time: "24:10", scheduled_at: "2026-12-25T00:10:00Z",
          expected_at: "2026-12-25T00:10:00Z", not_served: false, alternative_stop_id: null },
      ],
    };
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === "/api/v1/trips" && url.searchParams.get("service_day_from") === "2026-12-24"
          ? json({ items: [projected], next_cursor: null })
          : undefined
      )
    );
    await screen.findByRole("heading", { name: "Trips on this date" });

    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2026-12-24" } });

    const item = await waitFor(() => {
      const found = within(listAfter("Trips on this date")).getAllByRole("listitem");
      expect(found).toHaveLength(1);
      expect(found[0]).toHaveTextContent("Planned");
      return found[0];
    });
    expect(item).toHaveTextContent("23:30");
    expect(within(item).queryByRole("link")).not.toBeInTheDocument();
    // No disruption names a projected trip: those of its line and stops (Santos' diversion) show.
    expect(within(item).getByTestId("disruption-badge")).toHaveTextContent("Diversion");
  });

  it("test_fr_inf_04_asks_for_projected_trips_with_the_picked_date", async () => {
    const fetchMock = renderAt(`/lines/${LINE_3}`);
    await waitFor(() => expect(apiCalls(fetchMock, "/api/v1/trips")).not.toHaveLength(0));
    // The trips are requested at once, but the date field renders only once the line has loaded.
    const dateField = await screen.findByLabelText("Date");

    fireEvent.change(dateField, { target: { value: "2027-01-15" } });

    await waitFor(() =>
      expect(apiCalls(fetchMock, "/api/v1/trips").at(-1)?.url.searchParams.get("service_day_to")).toBe(
        "2027-01-15"
      )
    );
    for (const { url } of apiCalls(fetchMock, "/api/v1/trips")) {
      expect(url.searchParams.get("include_projected")).toBe("true");
      expect(url.searchParams.get("service_day_from")).toBe(url.searchParams.get("service_day_to"));
    }
    expect(apiCalls(fetchMock, "/api/v1/trips").at(-1)?.url.searchParams.get("service_day_from")).toBe(
      "2027-01-15"
    );
  });

  it("test_fr_inf_04_schedule_orders_trips_and_shows_only_current_notices", async () => {
    const resolved = {
      ...DISRUPTIONS[0],
      disruption_id: "11111111-2222-4333-8444-555555555555",
      status: "resolved" as const,
      description: "Ended early.",
    };
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === `/api/v1/lines/${LINE_3}/timetable`
          ? json({ ...TIMETABLE, trips: [...TIMETABLE.trips].reverse(), notices: [DISRUPTIONS[0], resolved] })
          : undefined
      )
    );

    await waitFor(() =>
      expect(within(rowContaining("Praça do Comércio")).getAllByRole("cell").map((c) => c.textContent)).toEqual([
        "07:15",
        "23:50",
      ])
    );
    const notices = screen.getByRole("list", { name: "Disruption notices" });
    expect(within(notices).getAllByRole("listitem")).toHaveLength(1);
    expect(notices).not.toHaveTextContent("Ended early.");
  });

  /** The schedule table's rows as [stop label, ...times], from the timetable answer `stopTimes`. */
  function scheduleWith(
    stopTimes: Array<{ sequence: number; stop_id: string; local_time: string }>,
    override?: (url: URL) => Response | undefined
  ) {
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch(
        (url) =>
          override?.(url) ??
          (url.pathname === `/api/v1/lines/${LINE_3}/timetable`
            ? json({ ...TIMETABLE, trips: [{ ...TIMETABLE.trips[0], stop_times: stopTimes }] })
            : undefined)
      )
    );
    return () => {
      // The schedule is the line page's only table.
      return within(screen.getByRole("table"))
        .getAllByRole("row")
        .slice(1)
        .map((row) => [
          within(row).getByRole("rowheader").textContent,
          ...within(row).getAllByRole("cell").map((c) => c.textContent),
        ]);
    };
  }

  it("test_fr_inf_04_timetable_rows_named_by_stop_id", async () => {
    // The line read disagrees with the timetable: staff changed the line between the two reads,
    // and it has no stop at sequence 5.
    const changedLine = {
      ...LINES[0],
      stops: [
        { sequence: 1, stop_id: ALCANTARA },
        { sequence: 2, stop_id: SANTOS },
      ],
    };
    const rows = scheduleWith(
      [
        { sequence: 5, stop_id: SANTOS, local_time: "07:40" },
        { sequence: 1, stop_id: COMERCIO, local_time: "07:15" },
        { sequence: 2, stop_id: SODRE, local_time: "07:22" },
      ],
      (url) => (url.pathname === `/api/v1/lines/${LINE_3}` ? json(changedLine) : undefined)
    );

    await waitFor(() =>
      expect(rows()).toEqual([
        ["Praça do Comércio ", "07:15"],
        ["Cais do Sodré ", "07:22"],
        ["Santos Planned disruption: Diversion", "07:40"],
      ])
    );
    expect(screen.queryByText(/#5/)).not.toBeInTheDocument();
  });

  it("test_fr_inf_04_timetable_stop_visited_twice", async () => {
    const rows = scheduleWith([
      { sequence: 1, stop_id: COMERCIO, local_time: "07:15" },
      { sequence: 2, stop_id: SODRE, local_time: "07:22" },
      { sequence: 3, stop_id: COMERCIO, local_time: "07:30" },
    ]);

    await waitFor(() =>
      expect(rows()).toEqual([
        ["Praça do Comércio ", "07:15"],
        ["Cais do Sodré ", "07:22"],
        ["Praça do Comércio ", "07:30"],
      ])
    );
  });

  it("test_fr_inf_04_timetable_stop_names_unavailable", async () => {
    const rows = scheduleWith(TIMETABLE.trips[0].stop_times, (url) =>
      url.pathname === "/api/v1/stops" ? errorResponse("DEPENDENCY_UNAVAILABLE", 503) : undefined
    );

    await waitFor(() =>
      expect(rows()).toEqual([
        ["Stop name unavailable ", "07:15"],
        ["Stop name unavailable ", "07:22"],
      ])
    );
  });

  it("test_fr_inf_04_rejected_date_is_not_reported_as_missing_line", async () => {
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === `/api/v1/lines/${LINE_3}/timetable`
          ? errorResponse("VALIDATION_ERROR", 400)
          : undefined
      )
    );

    expect(
      await screen.findByText(/The request was not accepted\. Check the date or filter and try again\./)
    ).toBeInTheDocument();
    expect(screen.queryByText(/does not exist/)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: /Praça do Comércio - Alcântara/ })).toBeInTheDocument();
  });

  it("test_fr_inf_05_trips_not_generated_yet_for_scheduled_date", async () => {
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === "/api/v1/trips" ? json({ items: [], next_cursor: null }) : undefined
      )
    );

    expect(
      await screen.findByText(
        "Live trip information for this date is not available yet. The schedule above shows the planned times."
      )
    ).toBeInTheDocument();
    expect(screen.queryByText("No trips run on this date.")).not.toBeInTheDocument();
  });

  it("test_nfr_avl_03_stop_names_unavailable_shows_retry", async () => {
    let failing = true;
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        failing && url.pathname === "/api/v1/stops"
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-stops")
          : undefined
      )
    );

    const alert = (
      await screen.findByText("Network information is temporarily unavailable. (Correlation ID: cid-stops)")
    ).closest("[role=alert]") as HTMLElement;
    const names = within(listAfter("Stops in order"))
      .getAllByRole("link")
      .map((l) => l.textContent);
    expect(names).toEqual(Array(4).fill("Stop name unavailable"));
    expect(screen.queryByText("Stop no longer in service")).not.toBeInTheDocument();

    failing = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(within(listAfter("Stops in order")).getAllByRole("link")[0]).toHaveTextContent("Praça do Comércio")
    );
  });

  it("test_fr_inf_08_filter_lists_unavailable_show_retry", async () => {
    renderAt(
      "/disruptions",
      networkFetch((url) =>
        url.pathname === "/api/v1/lines" ? errorResponse("DEPENDENCY_UNAVAILABLE", 503) : undefined
      )
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Network information is temporarily unavailable.");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByTestId("disruption-summary")).toHaveLength(2));
  });

  it("test_fr_inf_08_disruptions_unavailable_shows_retry", async () => {
    renderAt(
      "/disruptions",
      networkFetch((url) =>
        url.pathname === "/api/v1/disruptions"
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-disruptions")
          : undefined
      )
    );

    const alert = (
      await screen.findByText(
        "Network information is temporarily unavailable. (Correlation ID: cid-disruptions)"
      )
    ).closest("[role=alert]") as HTMLElement;
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Line" })).toBeInTheDocument();
  });

  it("test_fr_inf_06_departures_unavailable_keeps_stop_shown", async () => {
    renderAt(
      `/stops/${SODRE}`,
      networkFetch((url) =>
        url.pathname === `/api/v1/stops/${SODRE}/departures`
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-departures")
          : undefined
      )
    );

    const section = (await screen.findByRole("heading", { name: "Next departures" })).closest(
      "section"
    ) as HTMLElement;
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent(
      "Network information is temporarily unavailable. (Correlation ID: cid-departures)"
    );
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Cais do Sodré" })).toBeInTheDocument();
    await waitFor(() =>
      expect(within(listAfter("Lines serving this stop")).getAllByRole("link")).toHaveLength(2)
    );
  });

  it("test_fr_inf_04_schedule_unavailable_keeps_line_shown", async () => {
    renderAt(
      `/lines/${LINE_3}`,
      networkFetch((url) =>
        url.pathname === `/api/v1/lines/${LINE_3}/timetable`
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-timetable")
          : undefined
      )
    );

    const alert = (
      await screen.findByText(
        "Network information is temporarily unavailable. (Correlation ID: cid-timetable)"
      )
    ).closest("[role=alert]") as HTMLElement;
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    await waitFor(() =>
      expect(within(listAfter("Stops in order")).getAllByRole("link")).toHaveLength(4)
    );
  });

  it("test_nfr_com_05_gateway_error_shows_unavailable_with_retry", async () => {
    const fetchMock = renderAt(
      "/lines",
      networkFetch((url) =>
        url.pathname === "/api/v1/lines"
          ? new Response("<html>Bad Gateway</html>", { status: 502 })
          : undefined
      )
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Network information is temporarily unavailable.");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(apiCalls(fetchMock, "/api/v1/lines")).toHaveLength(2);
  });

  it("test_nfr_com_05_core_timeout_shows_unavailable_with_retry", async () => {
    const fetchMock = renderAt(
      "/lines",
      networkFetch((url) => {
        if (url.pathname === "/api/v1/lines") {
          // What fetch rejects with when the client's 200 ms timer aborts the request.
          throw Object.assign(new Error("The operation was aborted."), { name: "AbortError" });
        }
        return undefined;
      })
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/^Network information is temporarily unavailable\. \(Correlation ID: /);
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(apiCalls(fetchMock, "/api/v1/lines")).toHaveLength(2);
  });

  it("test_nfr_usa_01_section_link_marks_detail_pages_as_location", async () => {
    renderAt(`/lines/${LINE_3}`);
    const nav = screen.getByRole("navigation");
    const section = within(nav).getByRole("link", { name: "Lines & Stops" });
    expect(section).toHaveAttribute("aria-current", "true");

    fireEvent.click(
      await waitFor(() => within(listAfter("Stops in order")).getByRole("link", { name: "Cais do Sodré" }))
    );
    await screen.findByRole("heading", { level: 2, name: "Cais do Sodré" });
    expect(within(nav).getByRole("link", { name: "Lines & Stops" })).toHaveAttribute("aria-current", "true");

    fireEvent.click(within(nav).getByRole("link", { name: "Lines & Stops" }));
    await waitFor(() =>
      expect(within(nav).getByRole("link", { name: "Lines & Stops" })).toHaveAttribute("aria-current", "page")
    );
  });
});
