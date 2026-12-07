import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { I18nProvider } from "../i18n";
import {
  clock,
  DISRUPTIONS,
  errorResponse,
  json,
  LINE_3,
  LINE_7,
  networkFetch,
  SANTOS,
  SODRE,
  TRIP_CANCELLED,
  TRIP_DELAYED,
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

    const line3 = await screen.findByRole("link", { name: /3 Praça do Comércio - Alcântara/ });
    expect(line3).toHaveAttribute("href", `/lines/${LINE_3}`);
    expect(screen.getByRole("link", { name: /7 Praça do Comércio - Santos/ })).toBeInTheDocument();

    // FR-INF-09: no session exists and no consultation call carries a token.
    const calls = apiCalls(fetchMock);
    expect(calls.length).toBeGreaterThan(0);
    for (const { init } of calls) {
      expect((init?.headers as Record<string, string>).Authorization).toBeUndefined();
    }
  });

  it("test_fr_inf_03_search_stops_and_lines_serving_stop", async () => {
    const fetchMock = renderAt("/lines");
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

    const line3 = (await screen.findByRole("link", { name: /3 Praça do Comércio - Alcântara/ }))
      .closest("li") as HTMLElement;
    await waitFor(() =>
      expect(within(line3).getByTestId("disruption-badge")).toHaveTextContent(
        "Disruption: Diversion, Delay"
      )
    );
    const line7 = screen.getByRole("link", { name: /7 Praça do Comércio - Santos/ }).closest("li");
    expect(within(line7 as HTMLElement).queryByTestId("disruption-badge")).not.toBeInTheDocument();
    const santos = screen.getByRole("link", { name: "Santos" }).closest("li") as HTMLElement;
    expect(within(santos).getByTestId("disruption-badge")).toHaveTextContent(
      "Planned disruption: Diversion"
    );

    fireEvent.click(screen.getByRole("link", { name: /3 Praça do Comércio - Alcântara/ }));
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
      await screen.findByRole("link", { name: /3 Praça do Comércio - Alcântara/ })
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
      screen.getByRole("link", { name: /3 Praça do Comércio - Alcântara/ })
    ).toBeInTheDocument();
    expect(screen.queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });
});
