import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { errorResponse } from "../test/networkFixtures";
import { notificationCalls, notificationFetch, renderAt, type NotificationHandler } from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";

const passenger = tokenFor(PASSENGER_ID);
const countReads = (fetchMock: ReturnType<typeof notificationFetch>) =>
  notificationCalls(fetchMock, "/api/v1/notifications/unread-count").length;

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("Unread notification badge", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
  });

  it("test_fr_not_02_bell_shows_unread_count", async () => {
    const fetchMock = notificationFetch({ unread: 3 });
    renderAt("/lines", fetchMock, passenger);

    const bell = await screen.findByRole("link", { name: "Notifications, 3 unread notifications" });
    expect(within(bell).getByTestId("unread-badge")).toHaveTextContent("3");
    const [read] = notificationCalls(fetchMock, "/api/v1/notifications/unread-count");
    expect(read.headers.Authorization).toBe(`Bearer ${passenger}`);

    fireEvent.click(bell);
    expect(screen.getByRole("heading", { level: 2, name: "Notifications" })).toBeInTheDocument();
  });

  it("test_fr_not_02_badge_caps_and_hides", async () => {
    const many = renderAt("/lines", notificationFetch({ unread: 12 }), passenger);
    const bell = await screen.findByRole("link", { name: "Notifications, 12 unread notifications" });
    expect(within(bell).getByTestId("unread-badge")).toHaveTextContent("9+");
    many.unmount();

    const one = renderAt("/lines", notificationFetch({ unread: 1 }), passenger);
    expect(await screen.findByRole("link", { name: "Notifications, 1 unread notification" })).toBeInTheDocument();
    one.unmount();

    const fetchMock = notificationFetch({ unread: 0 });
    renderAt("/lines", fetchMock, passenger);
    await waitFor(() => expect(countReads(fetchMock)).toBe(1));
    expect(screen.getByRole("link", { name: "Notifications" })).toBeInTheDocument();
    expect(screen.queryByTestId("unread-badge")).not.toBeInTheDocument();
  });

  it("test_fr_not_02_count_refreshed_on_focus_and_every_minute", async () => {
    // Only the interval is faked; responses are read on real timers.
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = notificationFetch({ unread: 2 });
    renderAt("/lines", fetchMock, passenger);
    await screen.findByRole("link", { name: "Notifications, 2 unread notifications" });
    expect(countReads(fetchMock)).toBe(1);

    // The window regains focus.
    fetchMock.store.unread = 5;
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await screen.findByRole("link", { name: "Notifications, 5 unread notifications" });
    expect(countReads(fetchMock)).toBe(2);

    // 60 s pass while visible; not before.
    fetchMock.store.unread = 7;
    act(() => {
      vi.advanceTimersByTime(59_999);
    });
    expect(countReads(fetchMock)).toBe(2);
    act(() => {
      vi.advanceTimersByTime(1);
    });
    await screen.findByRole("link", { name: "Notifications, 7 unread notifications" });
    expect(countReads(fetchMock)).toBe(3);

    // Hidden: no reads, however long.
    act(() => setVisibility("hidden"));
    act(() => {
      vi.advanceTimersByTime(180_000);
      window.dispatchEvent(new Event("focus"));
    });
    expect(countReads(fetchMock)).toBe(3);

    // Visible again: read at once.
    fetchMock.store.unread = 8;
    act(() => setVisibility("visible"));
    await screen.findByRole("link", { name: "Notifications, 8 unread notifications" });
    expect(countReads(fetchMock)).toBe(4);
  });

  it("test_nfr_avl_03_badge_hidden_when_notification_down", async () => {
    let down = false;
    const override: NotificationHandler = (url) =>
      down && url.pathname === "/api/v1/notifications/unread-count"
        ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-count")
        : undefined;
    const fetchMock = notificationFetch({ unread: 3 }, override);
    renderAt("/lines", fetchMock, passenger);
    await screen.findByRole("link", { name: "Notifications, 3 unread notifications" });

    down = true;
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    const bell = await screen.findByRole("link", { name: "Notifications" });
    expect(screen.queryByTestId("unread-badge")).not.toBeInTheDocument();
    // Nothing else on the screen changes: no error notice, the session stays.
    expect(within(screen.getByRole("main")).queryByRole("alert")).not.toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(passenger);

    // The bell still opens the notifications screen.
    fireEvent.click(bell);
    expect(screen.getByRole("heading", { level: 2, name: "Notifications" })).toBeInTheDocument();
  });

  it("test_nfr_sec_01_badge_401_ends_session", async () => {
    const fetchMock = notificationFetch({ unread: 3 }, (url) =>
      url.pathname === "/api/v1/notifications/unread-count" ? errorResponse("AUTHENTICATION_REQUIRED", 401) : undefined
    );
    renderAt("/account", fetchMock, passenger);

    expect(await screen.findByText(/session has expired/i)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Notifications/ })).not.toBeInTheDocument();
  });

  it("test_fr_not_02_no_bell_for_visitor_or_staff", async () => {
    const visitorFetch = notificationFetch({ unread: 3 });
    const visitor = renderAt("/lines", visitorFetch);
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(screen.queryByRole("link", { name: /^Notifications/ })).not.toBeInTheDocument();
    visitor.unmount();

    const staffFetch = notificationFetch({ unread: 3 });
    renderAt("/lines", staffFetch, tokenFor(STAFF_ID, "staff"));
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await screen.findByRole("button", { name: /^Account menu/ });
    expect(screen.queryByRole("link", { name: /^Notifications/ })).not.toBeInTheDocument();

    expect(countReads(visitorFetch)).toBe(0);
    expect(countReads(staffFetch)).toBe(0);
  });
});
