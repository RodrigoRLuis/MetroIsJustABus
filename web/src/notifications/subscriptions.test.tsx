import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { errorResponse } from "../test/networkFixtures";
import {
  notificationCalls,
  notificationFetch,
  renderAt,
  SUB_LINE,
  SUB_STOP,
  SUB_TRIP,
} from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";

const passenger = tokenFor(PASSENGER_ID);
const all = () => [{ ...SUB_LINE }, { ...SUB_STOP }, { ...SUB_TRIP }];

describe("Subscriptions screen", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_sub_02_subscriptions_listed_with_names_and_state", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    renderAt("/subscriptions", fetchMock, passenger);

    const items = await screen.findAllByTestId("subscription");
    await waitFor(() => expect(items[2]).toHaveTextContent("Line 3 · 07:15 · 2026-12-07"));
    expect(items[0]).toHaveTextContent("3 Praça do Comércio - Alcântara");
    expect(items[0]).toHaveTextContent("TypeLine");
    expect(items[0]).toHaveTextContent("NotificationsOn");
    expect(within(items[0]).getByRole("link")).toHaveAttribute("href", `/lines/${SUB_LINE.target_id}`);
    expect(items[1]).toHaveTextContent("Cais do Sodré");
    expect(items[1]).toHaveTextContent("TypeStop");
    expect(items[1]).toHaveTextContent("NotificationsPaused");
    expect(items[2]).toHaveTextContent("TypeTrip");
    expect(within(items[2]).getByRole("link")).toHaveAttribute("href", `/trips/${SUB_TRIP.target_id}`);

    const [list] = notificationCalls(fetchMock, "/api/v1/subscriptions");
    expect(list.headers.Authorization).toBe(`Bearer ${passenger}`);
  });

  it("test_fr_sub_02_pause_resume_remove_from_list", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    renderAt("/subscriptions", fetchMock, passenger);

    const [line, stop] = await screen.findAllByTestId("subscription");
    fireEvent.click(within(line).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(line).toHaveTextContent("NotificationsPaused"));
    fireEvent.click(within(stop).getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(stop).toHaveTextContent("NotificationsOn"));
    fireEvent.click(within(line).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(screen.getAllByTestId("subscription")).toHaveLength(2));

    expect(fetchMock.store.subscriptions.map((s) => [s.target_type, s.active])).toEqual([
      ["stop", true],
      ["trip", true],
    ]);
  });

  it("test_fr_sub_02_removed_elsewhere_reloads_list", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    renderAt("/subscriptions", fetchMock, passenger);
    const [line] = await screen.findAllByTestId("subscription");
    // Removed in another tab after this list was read: the server answers 404.
    fetchMock.store.subscriptions = fetchMock.store.subscriptions.filter((s) => s.target_type !== "line");

    fireEvent.click(within(line).getByRole("button", { name: "Pause" }));

    await waitFor(() => expect(screen.getAllByTestId("subscription")).toHaveLength(2));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("test_fr_sub_02_core_unavailable_keeps_subscriptions_manageable", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    // Core answers 503 to every read; Notification works.
    const coreDown = Object.assign(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input));
        return url.host === "core" && url.pathname.startsWith("/api/")
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503)
          : fetchMock(input, init);
      },
      { mock: fetchMock.mock, store: fetchMock.store }
    ) as unknown as typeof fetchMock;
    renderAt("/subscriptions", coreDown, passenger);

    const items = await screen.findAllByTestId("subscription");
    await waitFor(() =>
      items.forEach((item) => expect(item).toHaveTextContent("Name not available right now"))
    );
    expect(items[0]).toHaveTextContent("TypeLine");
    fireEvent.click(within(items[0]).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(items[0]).toHaveTextContent("NotificationsPaused"));
  });

  it("test_fr_sub_02_item_no_longer_in_service", async () => {
    const gone = "0c6f9a8e-3b2d-4e1f-9a7c-5d4b3a2f1e0d";
    const fetchMock = notificationFetch({
      subscriptions: [
        { ...SUB_STOP, target_id: gone },
        { ...SUB_TRIP, target_id: gone },
      ],
    });
    renderAt("/subscriptions", fetchMock, passenger);

    const items = await screen.findAllByTestId("subscription");
    await waitFor(() =>
      items.forEach((item) => expect(item).toHaveTextContent("No longer in service"))
    );
  });

  it("test_fr_sub_02_no_subscriptions", async () => {
    renderAt("/subscriptions", notificationFetch(), passenger);

    expect(
      await screen.findByText(/You do not follow any line, stop or trip yet/)
    ).toBeInTheDocument();
  });

  it("test_nfr_sec_01_subscriptions_screen_visitor_and_staff", async () => {
    const visitor = notificationFetch();
    const view = renderAt("/subscriptions", visitor);
    expect(
      await screen.findByText(/Sign in with a passenger account to follow lines, stops and trips/)
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Notification preferences" })).not.toBeInTheDocument();
    view.unmount();

    const staff = notificationFetch();
    renderAt("/subscriptions", staff, tokenFor(STAFF_ID, "staff"));
    expect(await screen.findByRole("note")).toHaveTextContent("Subscriptions need a passenger account.");
    expect(notificationCalls(visitor)).toHaveLength(0);
    expect(notificationCalls(staff)).toHaveLength(0);
  });
});

describe("Notification preferences", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_sub_03_preferences_saved", async () => {
    const fetchMock = notificationFetch({ preferences: ["delay", "diversion"] });
    renderAt("/subscriptions", fetchMock, passenger);

    const delay = await screen.findByRole("checkbox", { name: "Delay" });
    expect(delay).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Cancellation" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Diversion" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Schedule change" })).not.toBeChecked();

    fireEvent.click(screen.getByRole("checkbox", { name: "Schedule change" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Cancellation" }));
    fireEvent.click(delay);
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

    expect(await screen.findByText("Preferences saved.")).toBeInTheDocument();
    const [put] = notificationCalls(fetchMock, "/api/v1/notification-preferences").filter(
      (c) => c.method === "PUT"
    );
    expect(put.headers.Authorization).toBe(`Bearer ${passenger}`);
    // The whole set, in the contract's order rather than the order of the clicks.
    expect(put.body).toEqual({ event_types: ["cancellation", "diversion", "schedule_change"] });
  });

  it("test_fr_sub_03_empty_preferences_warns", async () => {
    const fetchMock = notificationFetch({ preferences: ["delay"] });
    renderAt("/subscriptions", fetchMock, passenger);

    fireEvent.click(await screen.findByRole("checkbox", { name: "Delay" }));
    expect(
      screen.getByText("With nothing selected, you will not receive any notifications.")
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

    await screen.findByText("Preferences saved.");
    expect(fetchMock.store.preferences).toEqual([]);
  });

  it("test_fr_sub_03_preferences_unavailable_keeps_subscriptions", async () => {
    let down = true;
    const fetchMock = notificationFetch({ subscriptions: all() }, (url) =>
      down && url.pathname === "/api/v1/notification-preferences"
        ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-prefs")
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const section = (await screen.findByRole("heading", { name: "Notification preferences" })).closest(
      "section"
    )!;
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent("cid-prefs");
    expect(screen.getAllByTestId("subscription")).toHaveLength(3);

    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("checkbox", { name: "Delay" })).toBeChecked();
  });

  it("test_fr_sub_03_failed_save_can_be_repeated", async () => {
    let fail = true;
    const fetchMock = notificationFetch({}, (url, init) =>
      fail && url.pathname === "/api/v1/notification-preferences" && init?.method === "PUT"
        ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-save")
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    fireEvent.click(await screen.findByRole("checkbox", { name: "Delay" }));
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("cid-save");

    fail = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await screen.findByText("Preferences saved.");
    expect(fetchMock.store.preferences).toEqual(["cancellation", "diversion", "schedule_change"]);
    // The repeat sent the same body: PUT replaces the set, so it is safe.
    const puts = notificationCalls(fetchMock, "/api/v1/notification-preferences").filter(
      (c) => c.method === "PUT"
    );
    expect(puts.map((p) => p.body)).toEqual([puts[0].body, puts[0].body]);
  });
});
