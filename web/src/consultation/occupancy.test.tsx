import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../App";
import type { Trip } from "../api/coreNetwork";
import { createServiceClients } from "../api/services";
import { I18nProvider } from "../i18n";
import {
  ALCANTARA,
  clock,
  COMERCIO,
  errorResponse,
  json,
  LINE_3,
  TRIP_CANCELLED,
  TRIP_DELAYED,
} from "../test/networkFixtures";
import {
  occupancyOf,
  ticketingCalls,
  ticketingFetch,
  type TicketingFetch,
  type TicketingHandler,
} from "../test/ticketFixtures";
import { occupancyLevel } from "./TripOccupancy";

// The clock reads 2026-12-07T10:00Z: this trip left at 09:50Z and reaches its last stop at 10:20Z.
const RUNNING = "4c3b2a19-0f8e-4d7c-9b6a-5f4e3d2c1b0a";
const RUNNING_TRIP: Trip = {
  trip_id: RUNNING,
  line_id: LINE_3,
  schedule_id: "b9be73fe-1927-4c26-b743-56d3b00fa720",
  service_day: "2026-12-07",
  status: "scheduled",
  capacity: 40,
  updated_at: "2026-12-07T09:00:00Z",
  stops: [
    {
      sequence: 1,
      stop_id: COMERCIO,
      local_time: "09:50",
      scheduled_at: "2026-12-07T09:50:00Z",
      expected_at: "2026-12-07T09:50:00Z",
      not_served: false,
      alternative_stop_id: null,
    },
    {
      sequence: 2,
      stop_id: ALCANTARA,
      local_time: "10:20",
      scheduled_at: "2026-12-07T10:20:00Z",
      expected_at: "2026-12-07T10:20:00Z",
      not_served: false,
      alternative_stop_id: null,
    },
  ],
};

function renderTrip(tripId: string, override?: TicketingHandler, trip: Trip = RUNNING_TRIP) {
  const fetchMock: TicketingFetch = ticketingFetch(override);
  // Core answers the running trip, which the shared fixtures do not have.
  const routed = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    return url.host === "core" && url.pathname === `/api/v1/trips/${trip.trip_id}`
      ? json(trip)
      : fetchMock(input, init);
  };
  window.history.pushState({}, "", `/trips/${tripId}`);
  const clients = createServiceClients({
    coreBaseUrl: "http://core",
    ticketingBaseUrl: "http://ticketing",
    notificationBaseUrl: "http://notification",
    fetchImpl: routed as unknown as typeof fetch,
  });
  render(
    <I18nProvider>
      <App clients={clients} nowSeconds={clock} />
    </I18nProvider>
  );
  return fetchMock;
}

const occupancyPath = (tripId: string) => `/api/v1/trips/${tripId}/occupancy`;

describe("Trip occupancy indication", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_occ_05_running_trip_shows_occupancy_level", async () => {
    const fetchMock = renderTrip(RUNNING, (url) =>
      url.pathname === occupancyPath(RUNNING) ? json(occupancyOf(RUNNING, 30)) : undefined
    );

    const indication = await screen.findByTestId("occupancy");
    await waitFor(() =>
      expect(indication).toHaveTextContent("Occupancy: Busy · updated at 10:02")
    );
    const [call] = ticketingCalls(fetchMock, occupancyPath(RUNNING));
    expect(call.headers.Authorization).toBeUndefined();
  });

  it("test_fr_occ_05_observation_from_another_day_shows_its_date", async () => {
    // A trip with no boardings reports when Ticketing captured it, which can be days old.
    renderTrip(RUNNING, (url) =>
      url.pathname === occupancyPath(RUNNING)
        ? json({ ...occupancyOf(RUNNING, 0), observed_at: "2026-12-05T13:00:00Z" })
        : undefined
    );

    const indication = await screen.findByTestId("occupancy");
    await waitFor(() =>
      expect(indication).toHaveTextContent(
        "Occupancy: Seats available · updated on 5 Dec 2026, 13:00"
      )
    );
  });

  it("test_fr_occ_05_level_thresholds", () => {
    expect(occupancyLevel(occupancyOf(RUNNING, 27))).toBe("occupancy.level.seats");
    expect(occupancyLevel(occupancyOf(RUNNING, 28))).toBe("occupancy.level.busy");
    expect(occupancyLevel(occupancyOf(RUNNING, 40))).toBe("occupancy.level.full");
    expect(occupancyLevel({ ...occupancyOf(RUNNING, 38), available_capacity: 0 })).toBe(
      "occupancy.level.full"
    );
  });

  it("test_fr_occ_05_finished_or_cancelled_trip_reads_no_occupancy", async () => {
    // TRIP_DELAYED reached its last stop at 07:45Z; TRIP_CANCELLED does not run.
    for (const tripId of [TRIP_DELAYED, TRIP_CANCELLED]) {
      const fetchMock = renderTrip(tripId);
      expect(await screen.findByRole("table")).toBeInTheDocument();
      expect(screen.queryByTestId("occupancy")).not.toBeInTheDocument();
      expect(ticketingCalls(fetchMock, occupancyPath(tripId))).toHaveLength(0);
      document.body.innerHTML = "";
    }
  });

  it("test_fr_occ_05_no_occupancy_yet", async () => {
    renderTrip(RUNNING);

    expect(
      await screen.findByText("No occupancy information is available for this trip yet.")
    ).toBeInTheDocument();
  });

  it("test_fr_occ_05_occupancy_unavailable_keeps_trip_times", async () => {
    let down = true;
    renderTrip(RUNNING, (url) =>
      url.pathname === occupancyPath(RUNNING)
        ? down
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503)
          : json(occupancyOf(RUNNING, 40))
        : undefined
    );

    const notice = await screen.findByTestId("occupancy");
    expect(notice).toHaveTextContent("Occupancy information is temporarily unavailable.");
    expect(screen.getByRole("table")).toHaveTextContent("10:20");

    down = false;
    fireEvent.click(within(notice).getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.getByTestId("occupancy")).toHaveTextContent("Occupancy: Full")
    );
  });
});
