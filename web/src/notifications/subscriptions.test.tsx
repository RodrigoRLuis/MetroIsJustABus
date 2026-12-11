import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { errorResponse, TRIP_CANCELLED, TRIP_DELAYED, TRIPS } from "../test/networkFixtures";
import {
  notificationCalls,
  notificationFetch,
  renderAt,
  type NotificationFetch,
  SUB_LINE,
  SUB_STOP,
  SUB_TRIP,
} from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";

const passenger = tokenFor(PASSENGER_ID);
const all = () => [{ ...SUB_LINE }, { ...SUB_STOP }, { ...SUB_TRIP }];
/** 06:00Z on 7 Dec 2026, before the fixture trips run; the fixtures' clock is 10:00Z, after them. */
const early = () => Date.UTC(2026, 11, 7, 6, 0, 0) / 1000;

/** The fetch double, with core's or Notification's answer to some requests replaced or delayed. */
function around(
  fetchMock: NotificationFetch,
  handle: (url: URL, init: RequestInit | undefined, next: () => Promise<Response>) => Promise<Response> | undefined
) {
  return Object.assign(
    async (input: RequestInfo | URL, init?: RequestInit) =>
      handle(new URL(String(input)), init, () => fetchMock(input, init)) ?? fetchMock(input, init),
    { mock: fetchMock.mock, store: fetchMock.store }
  ) as unknown as NotificationFetch;
}

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

/** A subscription row's Type cell and its notifications state tag. */
const typeOf = (row: HTMLElement) => row.querySelector<HTMLElement>('td[data-label="Type"]')!;
const stateOf = (row: HTMLElement) => row.querySelector<HTMLElement>(".status-tag")!;

describe("Subscriptions screen", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_sub_02_subscriptions_listed_with_names_and_state", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    renderAt("/subscriptions", fetchMock, passenger, early);

    const items = await screen.findAllByTestId("subscription");
    await waitFor(() => expect(items[2]).toHaveTextContent("Line 3 · 07:15 · 2026-12-07"));
    // A table like the other lists, one row each (TD-021).
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Following",
      "Type",
      "Notifications",
      "Actions",
    ]);
    expect(items.every((item) => item.tagName === "TR")).toBe(true);
    expect(items[0]).toHaveTextContent("3 Praça do Comércio - Alcântara");
    expect(typeOf(items[0])).toHaveTextContent("Line");
    expect(stateOf(items[0])).toHaveTextContent("On");
    expect(within(items[0]).getByRole("link")).toHaveAttribute("href", `/lines/${SUB_LINE.target_id}`);
    expect(items[1]).toHaveTextContent("Cais do Sodré");
    expect(typeOf(items[1])).toHaveTextContent("Stop");
    expect(stateOf(items[1])).toHaveTextContent("Paused");
    expect(typeOf(items[2])).toHaveTextContent("Trip");
    expect(within(items[2]).getByRole("link")).toHaveAttribute("href", `/trips/${SUB_TRIP.target_id}`);

    const [list] = notificationCalls(fetchMock, "/api/v1/subscriptions");
    expect(list.headers.Authorization).toBe(`Bearer ${passenger}`);
  });

  it("test_fr_sub_02_subscriptions_searched_and_no_history_link", async () => {
    renderAt("/subscriptions", notificationFetch({ subscriptions: all() }), passenger, early);
    await waitFor(() => expect(screen.getAllByTestId("subscription")[1]).toHaveTextContent("Cais do Sodré"));

    // By the name of what is followed, its kind or its state, from a form that stays in view (TD-014).
    const box = screen.getByRole("searchbox", { name: "Search subscriptions" });
    expect(box.closest("form")).toHaveClass("search-form--sticky");
    fireEvent.change(box, { target: { value: "sodre" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("subscription")).toHaveLength(1);
    expect(screen.getByTestId("subscription")).toHaveTextContent("Cais do Sodré");
    fireEvent.change(box, { target: { value: "trip" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByTestId("subscription")).toHaveLength(1);
    expect(typeOf(screen.getByTestId("subscription"))).toHaveTextContent("Trip");

    // The notifications are in the top bar's bell, not a link here; Save preferences is on the right (TD-015).
    expect(screen.queryByRole("link", { name: "See your notifications" })).not.toBeInTheDocument();
    expect((await screen.findByRole("button", { name: "Save preferences" })).parentElement).toHaveClass(
      "btn-row--end"
    );
  });

  it("test_fr_sub_02_disruption_highlight_in_list", async () => {
    renderAt("/subscriptions", notificationFetch({ subscriptions: all() }), passenger, early);

    const [line, stop, trip] = await screen.findAllByTestId("subscription");
    // Line 3 has an active delay and a planned diversion; the trip has the delay; Cais do Sodré none.
    await waitFor(() =>
      expect(within(line).getByTestId("disruption-badge")).toHaveTextContent("Disruption: Diversion, Delay")
    );
    await waitFor(() => expect(within(trip).getByTestId("disruption-badge")).toHaveTextContent("Disruption"));
    expect(stop).toHaveTextContent("Cais do Sodré");
    expect(within(stop).queryByTestId("disruption-badge")).not.toBeInTheDocument();
  });

  it("test_nfr_dat_03_followed_trip_past_midnight", async () => {
    const late = {
      ...TRIPS[0],
      stops: [
        { ...TRIPS[0].stops[0], local_time: "24:35", scheduled_at: "2026-12-08T00:35:00Z", expected_at: "2026-12-08T00:35:00Z" },
      ],
    };
    const fetchMock = around(notificationFetch({ subscriptions: [{ ...SUB_TRIP }] }), (url) =>
      url.host === "core" && url.pathname === `/api/v1/trips/${TRIP_DELAYED}` ? Promise.resolve(json(late)) : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const [item] = await screen.findAllByTestId("subscription");
    // 24:35 of service day 7 Dec is 00:35 on 8 Dec, shown as the next day with the service day.
    await waitFor(() => expect(item).toHaveTextContent("Line 3 · 00:35 (next day) · 2026-12-07"));
  });

  it("test_fr_sub_02_trip_cancelled_withdrawn_or_run", async () => {
    const withdrawn = "6b1f0c2e-4d3a-4b5c-8e7f-9a0b1c2d3e4f";
    const subscriptions = [
      { ...SUB_TRIP, subscription_id: "sub-cancelled", target_id: TRIP_CANCELLED },
      { ...SUB_TRIP, subscription_id: "sub-withdrawn", target_id: withdrawn },
    ];
    const fetchMock = around(notificationFetch({ subscriptions }), (url) =>
      url.host === "core" && url.pathname === `/api/v1/trips/${withdrawn}`
        ? Promise.resolve(json({ ...TRIPS[0], trip_id: withdrawn, status: "withdrawn" }))
        : undefined
    );
    const view = renderAt("/subscriptions", fetchMock, passenger, early);

    const [cancelled, gone] = await screen.findAllByTestId("subscription");
    await waitFor(() => expect(cancelled).toHaveTextContent("Line 3 · 06:45 · 2026-12-07"));
    expect(cancelled).toHaveTextContent("Cancelled");
    await waitFor(() => expect(gone).toHaveTextContent("No longer in service"));
    view.unmount();

    // At 10:00Z the 07:15 trip has run: core still answers 200 for it.
    renderAt("/subscriptions", notificationFetch({ subscriptions: [{ ...SUB_TRIP }] }), passenger);
    const [ran] = await screen.findAllByTestId("subscription");
    await waitFor(() => expect(ran).toHaveTextContent("No longer in service"));
    expect(within(ran).queryByRole("link")).not.toBeInTheDocument();
  });

  it("test_fr_sub_02_pause_resume_remove_from_list", async () => {
    const fetchMock = notificationFetch({ subscriptions: all() });
    renderAt("/subscriptions", fetchMock, passenger);

    const [line, stop] = await screen.findAllByTestId("subscription");
    fireEvent.click(within(line).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(stateOf(line)).toHaveTextContent("Paused"));
    fireEvent.click(within(stop).getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(stateOf(stop)).toHaveTextContent("On"));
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

  it("test_nfr_avl_01_failed_pause_can_be_retried", async () => {
    let down = true;
    const fetchMock = notificationFetch({ subscriptions: all() }, (url, init) =>
      down && init?.method === "PATCH" ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-pause") : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const [line] = await screen.findAllByTestId("subscription");
    fireEvent.click(within(line).getByRole("button", { name: "Pause" }));
    // A failed action shows in the row right under its subscription (TD-021).
    const alert = await waitFor(() => within(line.nextElementSibling as HTMLElement).getByRole("alert"));
    expect(alert).toHaveTextContent("cid-pause");
    expect(stateOf(line)).toHaveTextContent("On");

    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(stateOf(line)).toHaveTextContent("Paused"));
    expect(within(line).queryByRole("alert")).not.toBeInTheDocument();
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
    expect(typeOf(items[0])).toHaveTextContent("Line");
    fireEvent.click(within(items[0]).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(stateOf(items[0])).toHaveTextContent("Paused"));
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
    expect(screen.queryByRole("heading", { name: "When to notify me" })).not.toBeInTheDocument();
    view.unmount();

    const staff = notificationFetch();
    renderAt("/subscriptions", staff, tokenFor(STAFF_ID, "staff"));
    expect(await screen.findByRole("note")).toHaveTextContent("Subscriptions need a passenger account.");
    expect(screen.queryByRole("heading", { name: "When to notify me" })).not.toBeInTheDocument();
    // No Notification call at all, so no windows read either.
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

  it("test_fr_sub_03_checkboxes_disabled_while_saving", async () => {
    let answer: () => void = () => undefined;
    const fetchMock = around(notificationFetch(), (url, init, next) =>
      url.pathname === "/api/v1/notification-preferences" && init?.method === "PUT"
        ? new Promise<void>((resolve) => (answer = resolve)).then(next)
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const delay = await screen.findByRole("checkbox", { name: "Delay" });
    fireEvent.click(delay);
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

    // A box ticked now would be overwritten by the answer, so none can be changed.
    await waitFor(() => expect(delay).toBeDisabled());
    expect(screen.getByRole("checkbox", { name: "Diversion" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save preferences" })).toBeDisabled();

    answer();
    await screen.findByText("Preferences saved.");
    expect(delay).toBeEnabled();
    expect(delay).not.toBeChecked();
  });

  it("test_nfr_sec_01_preferences_read_401_keeps_session_save_401_expires", async () => {
    let rejectRead = true;
    const fetchMock = notificationFetch({}, (url, init) =>
      url.pathname === "/api/v1/notification-preferences" &&
      (init?.method === "PUT" || rejectRead)
        ? errorResponse("AUTHENTICATION_REQUIRED", 401)
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const section = (await screen.findByRole("heading", { name: "Notification preferences" })).closest(
      "section"
    )!;
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent("Notifications could not confirm your sign-in.");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(passenger);

    rejectRead = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Delay" }));
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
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
