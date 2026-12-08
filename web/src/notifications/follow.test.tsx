import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { errorResponse, LINE_3, SODRE, TRIP_DELAYED } from "../test/networkFixtures";
import {
  notificationCalls,
  notificationFetch,
  renderAt,
  SUB_LINE,
} from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";

const passenger = tokenFor(PASSENGER_ID);

describe("Follow control on line, stop and trip screens", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_sub_01_passenger_follows_line_from_line_screen", async () => {
    const fetchMock = notificationFetch();
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);

    fireEvent.click(await screen.findByRole("button", { name: "Follow this line" }));

    expect(
      await screen.findByText("You follow this line and get notified about its changes.")
    ).toBeInTheDocument();
    const [create] = notificationCalls(fetchMock, "/api/v1/subscriptions").filter(
      (c) => c.method === "POST"
    );
    expect(create.headers.Authorization).toBe(`Bearer ${passenger}`);
    expect(create.body).toEqual({ target_type: "line", target_id: LINE_3 });
  });

  it("test_fr_sub_01_follow_stop_and_trip_targets", async () => {
    const fetchMock = notificationFetch();
    const view = renderAt(`/stops/${SODRE}`, fetchMock, passenger);
    fireEvent.click(await screen.findByRole("button", { name: "Follow this stop" }));
    await screen.findByText("You follow this stop and get notified about its changes.");
    view.unmount();

    renderAt(`/trips/${TRIP_DELAYED}`, fetchMock, passenger);
    fireEvent.click(await screen.findByRole("button", { name: "Follow this trip" }));
    await screen.findByText("You follow this trip and get notified about its changes.");

    const bodies = notificationCalls(fetchMock, "/api/v1/subscriptions")
      .filter((c) => c.method === "POST")
      .map((c) => c.body);
    expect(bodies).toEqual([
      { target_type: "stop", target_id: SODRE },
      { target_type: "trip", target_id: TRIP_DELAYED },
    ]);
  });

  it("test_fr_sub_02_pause_resume_and_stop_following_from_control", async () => {
    const fetchMock = notificationFetch({ subscriptions: [{ ...SUB_LINE }] });
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);

    const control = await screen.findByTestId("follow");
    fireEvent.click(await within(control).findByRole("button", { name: "Pause" }));
    expect(
      await screen.findByText("You follow this line, but its notifications are paused.")
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await screen.findByText("You follow this line and get notified about its changes.");
    fireEvent.click(screen.getByRole("button", { name: "Stop following" }));
    expect(await screen.findByRole("button", { name: "Follow this line" })).toBeInTheDocument();

    const writes = notificationCalls(fetchMock, "/api/v1/subscriptions/").map((c) => [c.method, c.body]);
    expect(writes).toEqual([
      ["PATCH", { active: false }],
      ["PATCH", { active: true }],
      ["DELETE", undefined],
    ]);
    expect(fetchMock.store.subscriptions).toEqual([]);
  });

  it("test_nfr_com_06_already_subscribed_reloads_and_shows_followed", async () => {
    // Another tab subscribed after this screen read the list: the subscribe answers 409.
    const fetchMock = notificationFetch();
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);
    const follow = await screen.findByRole("button", { name: "Follow this line" });
    fetchMock.store.subscriptions.push({ ...SUB_LINE });

    fireEvent.click(follow);

    expect(
      await screen.findByText("You follow this line and get notified about its changes.")
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    const lists = notificationCalls(fetchMock, "/api/v1/subscriptions").filter(
      (c) => c.method === "GET" && c.url.pathname === "/api/v1/subscriptions"
    );
    expect(lists).toHaveLength(2);
  });

  it("test_fr_sub_01_limit_reached_message", async () => {
    const fetchMock = notificationFetch({}, (url, init) =>
      url.pathname === "/api/v1/subscriptions" && init?.method === "POST"
        ? errorResponse("SUBSCRIPTION_LIMIT_REACHED", 422, "cid-limit")
        : undefined
    );
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);

    fireEvent.click(await screen.findByRole("button", { name: "Follow this line" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("You can follow at most 100 lines, stops and trips.");
    expect(alert).toHaveTextContent("cid-limit");
    expect(screen.getByRole("button", { name: "Follow this line" })).toBeEnabled();
  });

  it("test_nfr_avl_01_notification_down_keeps_line_screen_working", async () => {
    let down = true;
    const fetchMock = notificationFetch({}, (url) =>
      down && url.pathname.startsWith("/api/v1/")
        ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-notif")
        : undefined
    );
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);

    const control = await screen.findByTestId("follow");
    const alert = await within(control).findByRole("alert");
    expect(alert).toHaveTextContent("Subscriptions and notifications are temporarily unavailable.");
    expect(alert).toHaveTextContent("cid-notif");
    // The line, its stops and its timetable are still shown.
    expect(screen.getByRole("heading", { name: /Praça do Comércio - Alcântara/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Stops in order" })).toBeInTheDocument();

    down = false;
    fireEvent.click(within(control).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: "Follow this line" })).toBeInTheDocument();
  });

  it("test_nfr_sec_01_visitor_and_staff_see_no_follow_control", async () => {
    for (const token of [undefined, tokenFor(STAFF_ID, "staff")]) {
      const fetchMock = notificationFetch();
      const view = renderAt(`/lines/${LINE_3}`, fetchMock, token);
      expect(await screen.findByRole("heading", { name: /Praça do Comércio - Alcântara/ })).toBeInTheDocument();
      expect(screen.queryByTestId("follow")).not.toBeInTheDocument();
      expect(notificationCalls(fetchMock)).toHaveLength(0);
      view.unmount();
      window.sessionStorage.clear();
    }
  });

  it("test_nfr_sec_01_subscription_401_expires_session", async () => {
    const fetchMock = notificationFetch({}, (url) =>
      url.pathname === "/api/v1/subscriptions"
        ? errorResponse("AUTHENTICATION_REQUIRED", 401)
        : undefined
    );
    renderAt(`/lines/${LINE_3}`, fetchMock, passenger);

    await waitFor(() => expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull());
    expect(screen.queryByTestId("follow")).not.toBeInTheDocument();
  });
});
