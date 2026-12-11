import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { ALCANTARA, DISRUPTIONS, errorResponse, LINE_3, TRIP_DELAYED, TRIPS } from "../test/networkFixtures";
import {
  NOTIFICATIONS,
  notificationCalls,
  notificationFetch,
  notificationOf,
  renderAt,
} from "../test/notificationFixtures";
import { PASSENGER_ID, STAFF_ID, tokenFor } from "../test/ticketFixtures";
import { switchToPortuguese } from "../test/appMenu";

const passenger = tokenFor(PASSENGER_ID);
const onePage = (items = NOTIFICATIONS) => ({ "": { items, next_cursor: null } });

describe("Notification history screen", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_not_06_history_listed_with_sentence_details_and_times", async () => {
    const fetchMock = notificationFetch({ pages: onePage([NOTIFICATIONS[0]]) });
    renderAt("/notifications", fetchMock, passenger);

    const item = await screen.findByTestId("notification");
    expect(item).toHaveTextContent("Delay A trip you follow is delayed.");
    // Refresh is to the right of the description (redesign-web-shell TD-015).
    const refresh = screen.getByRole("button", { name: "Refresh" });
    expect(refresh.parentElement).toHaveClass("split-row");
    expect(refresh.previousElementSibling).toHaveTextContent("Changes to the lines, stops and trips you follow");
    await waitFor(() => expect(item).toHaveTextContent("Line 3 · Trip 07:15 · 2026-12-07"));
    expect(within(item).getByRole("link")).toHaveAttribute("href", `/trips/${TRIP_DELAYED}`);
    // The change and its delivery, in Lisbon time (UTC in December).
    expect(item).toHaveTextContent("Happened7 Dec 2026, 07:20");
    expect(item).toHaveTextContent("Delivered7 Dec 2026, 07:20");

    const [call] = notificationCalls(fetchMock, "/api/v1/notifications");
    expect(call.headers.Authorization).toBe(`Bearer ${passenger}`);
    expect(Object.fromEntries(call.url.searchParams)).toEqual({ limit: "20" });
  });

  it("test_fr_not_02_snapshot_details_per_change_type", async () => {
    renderAt("/notifications", notificationFetch({ pages: onePage() }), passenger);

    const [, disruption, schedule, line, stop] = await screen.findAllByTestId("notification");
    expect(disruption).toHaveTextContent("A new disruption affects something you follow.");
    expect(disruption).toHaveTextContent("Santos is not served because of road works");
    expect(disruption).toHaveTextContent("From 8 Dec 2026, 06:00 until 8 Dec 2026, 20:00");
    // The type is one tag in the title row, not repeated in the details.
    expect(within(disruption).getAllByText("Diversion")).toHaveLength(1);
    await waitFor(() =>
      expect(schedule).toHaveTextContent("Line 3 · Winter weekdays (2026-12-14 – 2027-03-20)")
    );
    expect(schedule).toHaveTextContent("Schedule change A new schedule was published for a line you follow.");
    expect(line).toHaveTextContent("A line you follow changed.");
    expect(within(line).getByRole("link")).toHaveTextContent("3 Praça do Comércio - Alcântara");
    expect(within(line).getByRole("link")).toHaveAttribute("href", `/lines/${LINE_3}`);
    expect(stop).toHaveTextContent("A stop you follow is no longer in service.");
    expect(within(stop).getByRole("link")).toHaveAttribute("href", `/stops/${ALCANTARA}`);
    expect(within(stop).getByRole("link")).toHaveTextContent("Alcântara");
  });

  it("test_fr_not_06_reinstated_trip_text_by_event_type", async () => {
    // #129 marks a trip brought back inside an open cancellation as `cancellation` and a trip that
    // runs again as `schedule_change` (TD-003 of add-notification-matching-and-delivery).
    const stillCancelled = notificationOf(6, "core.trip.reinstated", "cancellation", {
      ...TRIPS[0],
      status: "cancelled",
    });
    const runsAgain = notificationOf(7, "core.trip.reinstated", "schedule_change", { ...TRIPS[0] });
    renderAt("/notifications", notificationFetch({ pages: onePage([stillCancelled, runsAgain]) }), passenger);

    const [cancelled, again] = await screen.findAllByTestId("notification");
    expect(cancelled).toHaveTextContent(
      "Cancellation A trip you follow is back in the schedule but stays cancelled."
    );
    expect(again).toHaveTextContent("Schedule change A trip you follow runs again.");
    // Both keep the trip's details.
    await waitFor(() => expect(cancelled).toHaveTextContent("Line 3 · Trip 07:15 · 2026-12-07"));
    expect(again).toHaveTextContent("Line 3 · Trip 07:15 · 2026-12-07");

    switchToPortuguese();
    expect(cancelled).toHaveTextContent("Uma viagem que segue voltou ao horário, mas continua cancelada.");
    expect(again).toHaveTextContent("Uma viagem que segue volta a realizar-se.");
  });

  it("test_nfr_dat_03_trip_notification_past_midnight", async () => {
    const lateTrip = {
      ...TRIPS[0],
      stops: [{ ...TRIPS[0].stops[0], local_time: "24:35", scheduled_at: "2026-12-08T00:35:00Z" }],
    };
    const late = notificationOf(9, "core.trip.cancelled", "cancellation", lateTrip);
    renderAt("/notifications", notificationFetch({ pages: onePage([late]) }), passenger);

    const item = await screen.findByTestId("notification");
    // 24:35 of service day 7 Dec is 00:35 on 8 Dec, shown as the next day with the service day.
    expect(item).toHaveTextContent("Trip 00:35 (next day) · 2026-12-07");
  });

  it("test_fr_not_02_unknown_change_type_generic_sentence", async () => {
    const unknown = notificationOf(7, "core.trip.teleported", "schedule_change", { trip_id: TRIP_DELAYED });
    const broken = notificationOf(8, "core.line.updated", "schedule_change", { code: 3 });
    renderAt("/notifications", notificationFetch({ pages: onePage([unknown, broken]) }), passenger);

    const [first, second] = await screen.findAllByTestId("notification");
    expect(first).toHaveTextContent("Schedule change Something you follow changed.");
    expect(within(first).queryByRole("link")).not.toBeInTheDocument();
    expect(first).toHaveTextContent("Delivered7 Dec 2026, 07:20");
    // A known change whose snapshot lacks the expected fields keeps its sentence, without details.
    expect(second).toHaveTextContent("A line you follow changed.");
    expect(within(second).queryByRole("link")).not.toBeInTheDocument();
  });

  it("test_fr_not_02_invalid_snapshot_time_keeps_screen", async () => {
    const invalid = notificationOf(6, "core.disruption.registered", "diversion", {
      ...DISRUPTIONS[0],
      starts_at: "not-a-date",
    });
    const badEnd = notificationOf(7, "core.disruption.updated", "diversion", {
      ...DISRUPTIONS[0],
      ends_at: "2026-13-45T99:00:00Z",
    });
    renderAt("/notifications", notificationFetch({ pages: onePage([invalid, badEnd]) }), passenger);

    const [first, second] = await screen.findAllByTestId("notification");
    expect(first).toHaveTextContent("A new disruption affects something you follow.");
    expect(first).not.toHaveTextContent("From");
    expect(first).toHaveTextContent("Delivered7 Dec 2026, 07:20");
    // A readable start with an unreadable end shows the start only.
    expect(second).toHaveTextContent("From 8 Dec 2026, 06:00");
    expect(second).not.toHaveTextContent("until");
  });

  it("test_nfr_dat_03_times_across_dst_change", async () => {
    // Lisbon leaves summer time at 01:00Z on 25 Oct 2026: 00:30Z is 01:30 WEST, 01:30Z is 01:30 WET.
    const change = {
      ...notificationOf(8, "core.line.updated", "schedule_change", {}),
      occurred_at: "2026-10-25T00:30:00Z",
      delivered_at: "2026-10-25T01:30:00Z",
    };
    renderAt("/notifications", notificationFetch({ pages: onePage([change]) }), passenger);

    const item = await screen.findByTestId("notification");
    expect(item).toHaveTextContent("Happened25 Oct 2026, 01:30");
    expect(item).toHaveTextContent("Delivered25 Oct 2026, 01:30");
  });

  it("test_fr_not_06_older_pages_appended", async () => {
    const fetchMock = notificationFetch({
      pages: {
        "": { items: NOTIFICATIONS.slice(0, 2), next_cursor: "cursor-2" },
        "cursor-2": { items: NOTIFICATIONS.slice(2), next_cursor: null },
      },
    });
    renderAt("/notifications", fetchMock, passenger);

    expect(await screen.findAllByTestId("notification")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Show older notifications" }));

    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(5));
    expect(screen.queryByRole("button", { name: "Show older notifications" })).not.toBeInTheDocument();
    const cursors = notificationCalls(fetchMock, "/api/v1/notifications")
      .filter((c) => c.url.pathname === "/api/v1/notifications")
      .map((c) => c.url.searchParams.get("cursor"));
    expect(cursors).toEqual([null, "cursor-2"]);
    // Older notifications were delivered before the first page's newest, so they are not marked again (TD-004).
    expect(notificationCalls(fetchMock, "/api/v1/notifications/read")).toHaveLength(1);

    // Refresh reads the first page again and replaces the list.
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(2));
  });

  it("test_fr_not_06_empty_history", async () => {
    renderAt("/notifications", notificationFetch(), passenger);

    expect(await screen.findByText("You have no notifications yet.")).toBeInTheDocument();
  });

  it("test_nfr_avl_01_history_unavailable_keeps_shown_pages", async () => {
    let down = true;
    const fetchMock = notificationFetch(
      {
        pages: {
          "": { items: NOTIFICATIONS.slice(0, 2), next_cursor: "cursor-2" },
          "cursor-2": { items: NOTIFICATIONS.slice(2), next_cursor: null },
        },
      },
      (url) =>
        down && url.searchParams.get("cursor") === "cursor-2"
          ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-page")
          : undefined
    );
    renderAt("/notifications", fetchMock, passenger);

    fireEvent.click(await screen.findByRole("button", { name: "Show older notifications" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("cid-page");
    expect(screen.getAllByTestId("notification")).toHaveLength(2);
    // The client's one automatic retry of a read was used before the message.
    expect(
      notificationCalls(fetchMock, "/api/v1/notifications").filter(
        (c) => c.url.searchParams.get("cursor") === "cursor-2"
      )
    ).toHaveLength(2);

    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(5));
  });

  it("test_nfr_sec_01_history_visitor_staff_and_read_401", async () => {
    const visitor = notificationFetch();
    let view = renderAt("/notifications", visitor);
    expect(await screen.findByText(/Sign in with a passenger account/)).toBeInTheDocument();
    view.unmount();

    const staff = notificationFetch();
    view = renderAt("/notifications", staff, tokenFor(STAFF_ID, "staff"));
    expect(await screen.findByRole("note")).toHaveTextContent("Notifications need a passenger account.");
    view.unmount();
    window.sessionStorage.clear();
    expect(notificationCalls(visitor)).toHaveLength(0);
    expect(notificationCalls(staff)).toHaveLength(0);

    // A `401` to the read is a Notification fault: the message offers a retry and the session is kept.
    let reject = true;
    const rejected = notificationFetch({ pages: onePage([NOTIFICATIONS[0]]) }, (url) =>
      reject && url.pathname === "/api/v1/notifications" ? errorResponse("AUTHENTICATION_REQUIRED", 401) : undefined
    );
    renderAt("/notifications", rejected, passenger);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Notifications could not confirm your sign-in.");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(passenger);
    reject = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("notification")).toBeInTheDocument();
  });

  describe("read state", () => {
    const markCalls = (fetchMock: ReturnType<typeof notificationFetch>) =>
      notificationCalls(fetchMock, "/api/v1/notifications/read");
    const newest = { ...NOTIFICATIONS[0], delivered_at: "2026-12-07T07:45:02.118420Z" };
    const older = { ...NOTIFICATIONS[1], read_at: "2026-12-07T07:30:00Z" };

    it("test_fr_not_06_opening_history_marks_read", async () => {
      const fetchMock = notificationFetch({ unread: 4, pages: onePage([newest, older]) });
      renderAt("/notifications", fetchMock, passenger);

      // The badge shows the count until the screen marks the notifications read.
      await waitFor(() => expect(markCalls(fetchMock)).toHaveLength(1));
      const [call] = markCalls(fetchMock);
      expect(call.method).toBe("POST");
      expect(call.headers.Authorization).toBe(`Bearer ${passenger}`);
      expect(call.body).toEqual({ up_to: "2026-12-07T07:45:02.118420Z" });
      // The badge takes the count the answer gives.
      await waitFor(() => expect(screen.getByRole("link", { name: "Notifications" })).toBeInTheDocument());
      expect(screen.queryByTestId("unread-badge")).not.toBeInTheDocument();

      // Older pages do not mark again; Refresh does.
      fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
      await waitFor(() => expect(markCalls(fetchMock)).toHaveLength(2));
    });

    it("test_fr_not_06_empty_history_marks_nothing", async () => {
      const fetchMock = notificationFetch({ unread: 0 });
      renderAt("/notifications", fetchMock, passenger);

      expect(await screen.findByText("You have no notifications yet.")).toBeInTheDocument();
      expect(markCalls(fetchMock)).toHaveLength(0);
    });

    it("test_fr_not_06_unread_highlighted", async () => {
      renderAt("/notifications", notificationFetch({ unread: 1, pages: onePage([newest, older]) }), passenger);

      const [unread, read] = await screen.findAllByTestId("notification");
      expect(unread).toHaveClass("notification--unread");
      expect(within(unread).getByText("Unread")).toBeInTheDocument();
      expect(read).not.toHaveClass("notification--unread");
      expect(within(read).queryByText("Unread")).not.toBeInTheDocument();
      // The highlight stays for the visit after the marking succeeded.
      await waitFor(() => expect(screen.queryByTestId("unread-badge")).not.toBeInTheDocument());
      expect(within(unread).getByText("Unread")).toBeInTheDocument();

      switchToPortuguese();
      expect(within(unread).getByText("Por ler")).toBeInTheDocument();
    });

    it("test_nfr_com_05_mark_read_failure_keeps_list", async () => {
      for (const failure of [
        () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-mark"),
        () => Promise.reject(new TypeError("Failed to fetch")),
      ]) {
        window.sessionStorage.clear();
        const fetchMock = notificationFetch({ unread: 2, pages: onePage([newest, older]) }, (url, init) =>
          url.pathname === "/api/v1/notifications/read" && init?.method === "POST"
            ? (failure() as unknown as Response)
            : undefined
        );
        const view = renderAt("/notifications", fetchMock, passenger);

        await waitFor(() => expect(markCalls(fetchMock)).toHaveLength(1));
        expect(await screen.findAllByTestId("notification")).toHaveLength(2);
        // No error message for a marking the passenger did not ask for, and the badge keeps its count.
        expect(within(screen.getByRole("main")).queryByRole("alert")).not.toBeInTheDocument();
        expect(await screen.findByRole("link", { name: "Notifications, 2 unread notifications" })).toBeInTheDocument();
        // Sent once, never retried by the client.
        expect(markCalls(fetchMock)).toHaveLength(1);
        view.unmount();
      }
    });

    it("test_nfr_sec_01_mark_read_401_ends_session", async () => {
      const fetchMock = notificationFetch({ unread: 2, pages: onePage([newest]) }, (url, init) =>
        url.pathname === "/api/v1/notifications/read" && init?.method === "POST"
          ? errorResponse("AUTHENTICATION_REQUIRED", 401)
          : undefined
      );
      renderAt("/notifications", fetchMock, passenger);

      await waitFor(() => expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull());
      expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
    });
  });
});
