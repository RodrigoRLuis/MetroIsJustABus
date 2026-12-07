import { describe, expect, it } from "vitest";
import { BackendClient } from "./client";
import { CoreNetworkClient } from "./coreNetwork";
import {
  json,
  LINE_3,
  LINES,
  networkFetch,
  SODRE,
  TRIP_DELAYED,
  TRIPS,
} from "../test/networkFixtures";

function clientWith(fetchMock: ReturnType<typeof networkFetch>) {
  return new CoreNetworkClient(
    new BackendClient({
      baseUrl: "http://core.local",
      fetchImpl: fetchMock as unknown as typeof fetch,
    })
  );
}

describe("CoreNetworkClient", () => {
  it("test_fr_inf_09_consultation_calls_send_no_token", async () => {
    const fetchMock = networkFetch();
    const network = clientWith(fetchMock);

    await network.listLines();
    await network.getLine(LINE_3);
    await network.getLineTimetable(LINE_3, "2026-12-07");
    await network.listStops("sodré");
    await network.getStop(SODRE);
    await network.listStopDepartures(SODRE);
    await network.listDisruptions({ lineId: LINE_3, stopId: SODRE });
    await network.getTrip(TRIP_DELAYED);

    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls).toEqual([
      "http://core.local/api/v1/lines",
      `http://core.local/api/v1/lines/${LINE_3}`,
      `http://core.local/api/v1/lines/${LINE_3}/timetable?date=2026-12-07`,
      "http://core.local/api/v1/stops?name=sodr%C3%A9",
      `http://core.local/api/v1/stops/${SODRE}`,
      `http://core.local/api/v1/stops/${SODRE}/departures?limit=10`,
      `http://core.local/api/v1/disruptions?line_id=${LINE_3}&stop_id=${SODRE}`,
      `http://core.local/api/v1/trips/${TRIP_DELAYED}`,
    ]);
    for (const [, init] of fetchMock.mock.calls) {
      const headers = init?.headers as Record<string, string>;
      expect(init?.method).toBe("GET");
      expect(headers.Authorization).toBeUndefined();
      expect(headers["X-Correlation-Id"]).toBeTruthy();
    }
  });

  it("test_fr_inf_05_trips_for_day_follow_cursor_and_order_by_departure", async () => {
    const [delayed, cancelled] = TRIPS;
    const newer = { ...delayed, updated_at: "2026-12-07T08:00:00Z", status: "cancelled" as const };
    const fetchMock = networkFetch((url) => {
      if (url.pathname !== "/api/v1/trips") return undefined;
      // Pages come ordered by updated_at; the delayed trip changes while the client pages.
      return url.searchParams.get("cursor") === "page-2"
        ? json({ items: [newer], next_cursor: null })
        : json({ items: [delayed, cancelled], next_cursor: "page-2" });
    });

    const trips = await clientWith(fetchMock).listTripsForDay(LINE_3, "2026-12-07");

    expect(trips.map((t) => t.trip_id)).toEqual([cancelled.trip_id, delayed.trip_id]);
    expect(trips[1].status).toBe("cancelled");
    const first = new URL(String(fetchMock.mock.calls[0][0]));
    expect(first.searchParams.get("line_id")).toBe(LINE_3);
    expect(first.searchParams.get("service_day_from")).toBe("2026-12-07");
    expect(first.searchParams.get("service_day_to")).toBe("2026-12-07");
    expect(new URL(String(fetchMock.mock.calls[1][0])).searchParams.get("cursor")).toBe("page-2");
  });

  it("test_fr_inf_05_trips_for_day_compare_updated_at_as_instants", async () => {
    const [delayed] = TRIPS;
    // `utc_instant` allows fractional seconds; as text "...00.5Z" sorts before "...00Z".
    const older = { ...delayed, updated_at: "2026-12-07T08:00:00Z" };
    const newer = { ...delayed, updated_at: "2026-12-07T08:00:00.5Z", status: "cancelled" as const };
    const fetchMock = networkFetch((url) => {
      if (url.pathname !== "/api/v1/trips") return undefined;
      return url.searchParams.get("cursor") === "page-2"
        ? json({ items: [newer], next_cursor: null })
        : json({ items: [older], next_cursor: "page-2" });
    });

    const trips = await clientWith(fetchMock).listTripsForDay(LINE_3, "2026-12-07");

    expect(trips).toHaveLength(1);
    expect(trips[0].status).toBe("cancelled");
  });

  it("test_nfr_com_05_gateway_error_is_retried_once", async () => {
    let calls = 0;
    const fetchMock = networkFetch((url) => {
      if (url.pathname !== "/api/v1/lines") return undefined;
      calls += 1;
      // nginx answers 502 with an HTML page while core's container restarts.
      return calls === 1
        ? new Response("<html>Bad Gateway</html>", { status: 502 })
        : json({ items: LINES });
    });

    const lines = await clientWith(fetchMock).listLines();

    expect(lines).toHaveLength(LINES.length);
    expect(calls).toBe(2);
  });
});
