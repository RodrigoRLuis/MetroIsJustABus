import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import type { TimeWindow } from "../api/notification";
import { SESSION_STORAGE_KEY } from "../auth/AuthContext";
import { errorResponse } from "../test/networkFixtures";
import {
  notificationCalls,
  notificationFetch,
  type NotificationFetch,
  renderAt,
  SUB_LINE,
} from "../test/notificationFixtures";
import { PASSENGER_ID, tokenFor } from "../test/ticketFixtures";
import { switchToPortuguese } from "../test/appMenu";

const passenger = tokenFor(PASSENGER_ID);
const WINDOWS_PATH = "/api/v1/notification-preferences/time-windows";
const COMMUTE: TimeWindow = { days: ["mon", "tue", "wed", "thu", "fri"], start: "07:00", end: "09:30" };
const SATURDAY_NIGHT: TimeWindow = { days: ["sat"], start: "22:00", end: "02:00" };

/** The windows section, once its read has answered. */
const section = async () =>
  (await screen.findByRole("heading", { name: "When to notify me" })).closest("section")!;
const windows = (scope: HTMLElement) => within(scope).queryAllByTestId("time-window");
const type = (field: HTMLElement, value: string) => fireEvent.change(field, { target: { value } });
const puts = (fetchMock: NotificationFetch) =>
  notificationCalls(fetchMock, WINDOWS_PATH).filter((call) => call.method === "PUT");

/** Adds a window and fills it in; days are ticked in the order given. */
function addWindow(scope: HTMLElement, days: string[], start: string, end: string) {
  fireEvent.click(within(scope).getByRole("button", { name: "Add a window" }));
  const added = windows(scope).at(-1)!;
  days.forEach((day) => fireEvent.click(within(added).getByRole("checkbox", { name: day })));
  type(within(added).getByLabelText("Start"), start);
  type(within(added).getByLabelText("End"), end);
  return added;
}

const save = (scope: HTMLElement) =>
  fireEvent.click(within(scope).getByRole("button", { name: "Save windows" }));

describe("Notification time windows", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("test_fr_sub_04_no_windows_means_any_time", async () => {
    const fetchMock = notificationFetch();
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    expect(
      await within(scope).findByText("You have no time windows, so you receive notifications at any time.")
    ).toBeInTheDocument();
    expect(windows(scope)).toHaveLength(0);
    const [read] = notificationCalls(fetchMock, WINDOWS_PATH);
    expect(read.headers.Authorization).toBe(`Bearer ${passenger}`);
  });

  it("test_fr_sub_04_add_window_centred_and_save_on_the_right", async () => {
    renderAt("/subscriptions", notificationFetch(), passenger);
    const scope = await section();
    // Add window in the middle under the list, Save windows on the right (redesign-web-shell TD-015).
    const add = await within(scope).findByRole("button", { name: "Add a window" });
    expect(add.parentElement).toHaveClass("btn-row", "btn-row--center");
    expect(within(scope).getByRole("button", { name: "Save windows" }).parentElement).toHaveClass(
      "btn-row",
      "btn-row--end"
    );
  });

  it("test_fr_sub_04_window_added_and_saved", async () => {
    const fetchMock = notificationFetch();
    const view = renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findByRole("button", { name: "Add a window" });
    addWindow(scope, ["Friday", "Monday"], "07:00", "09:30");
    expect(within(scope).getByText("You have unsaved changes.")).toBeInTheDocument();
    save(scope);

    expect(await within(scope).findByText("Time windows saved.")).toBeInTheDocument();
    const [put] = puts(fetchMock);
    expect(put.headers.Authorization).toBe(`Bearer ${passenger}`);
    // Days in the contract's order, not the order they were ticked in.
    expect(put.body).toEqual({ time_windows: [{ days: ["mon", "fri"], start: "07:00", end: "09:30" }] });
    expect(within(scope).queryByText("You have unsaved changes.")).not.toBeInTheDocument();
    view.unmount();

    // Opened again, the screen shows what Notification stored.
    renderAt("/subscriptions", fetchMock, passenger);
    const again = await section();
    const [shown] = await within(again).findAllByTestId("time-window");
    expect(within(shown).getByRole("checkbox", { name: "Monday" })).toBeChecked();
    expect(within(shown).getByRole("checkbox", { name: "Friday" })).toBeChecked();
    expect(within(shown).getByRole("checkbox", { name: "Tuesday" })).not.toBeChecked();
    expect(within(shown).getByLabelText("Start")).toHaveValue("07:00");
    expect(within(shown).getByLabelText("End")).toHaveValue("09:30");
  });

  it("test_fr_sub_04_unsaved_note_only_after_a_change", async () => {
    // Notification is Flask, which sorts JSON keys: `end` arrives before `start`.
    const fromFlask = { days: ["mon", "fri"], end: "09:30", start: "07:00" } as unknown as TimeWindow;
    renderAt("/subscriptions", notificationFetch({ timeWindows: [fromFlask] }), passenger);

    const scope = await section();
    const [shown] = await within(scope).findAllByTestId("time-window");
    expect(within(scope).queryByText("You have unsaved changes.")).not.toBeInTheDocument();

    fireEvent.click(within(shown).getByRole("checkbox", { name: "Tuesday" }));
    expect(within(scope).getByText("You have unsaved changes.")).toBeInTheDocument();
    // Undoing the change brings the list back to what is stored.
    fireEvent.click(within(shown).getByRole("checkbox", { name: "Tuesday" }));
    expect(within(scope).queryByText("You have unsaved changes.")).not.toBeInTheDocument();
  });

  it("test_fr_sub_04_windows_changed_and_removed", async () => {
    const fetchMock = notificationFetch({ timeWindows: [COMMUTE, SATURDAY_NIGHT] });
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    const [first] = await within(scope).findAllByTestId("time-window");
    type(within(first).getByLabelText("End"), "10:00");
    fireEvent.click(within(scope).getByRole("button", { name: "Remove window 2" }));
    expect(windows(scope)).toHaveLength(1);
    save(scope);

    await within(scope).findByText("Time windows saved.");
    expect(fetchMock.store.timeWindows).toEqual([{ ...COMMUTE, end: "10:00" }]);

    fireEvent.click(within(scope).getByRole("button", { name: "Remove window 1" }));
    expect(
      within(scope).getByText("You have no time windows, so you receive notifications at any time.")
    ).toBeInTheDocument();
    save(scope);
    await within(scope).findByText("Time windows saved.");
    expect(puts(fetchMock).at(-1)!.body).toEqual({ time_windows: [] });
    expect(fetchMock.store.timeWindows).toEqual([]);
  });

  it("test_fr_sub_04_window_past_midnight_and_whole_day", async () => {
    const fetchMock = notificationFetch({
      timeWindows: [SATURDAY_NIGHT, { days: ["sat", "sun"], start: "00:00", end: "00:00" }, COMMUTE],
    });
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findAllByTestId("time-window");
    const spans = within(scope).getAllByTestId("window-span");
    expect(spans.map((span) => span.textContent)).toEqual([
      "From 22:00 until 02:00 the next day",
      "All day",
      "From 07:00 until 09:30",
    ]);
    save(scope);
    await within(scope).findByText("Time windows saved.");
    expect(puts(fetchMock)[0].body).toEqual({
      time_windows: [SATURDAY_NIGHT, { days: ["sat", "sun"], start: "00:00", end: "00:00" }, COMMUTE],
    });
  });

  it("test_nfr_dat_03_window_times_sent_as_wall_clock", async () => {
    const fetchMock = notificationFetch();
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findByRole("button", { name: "Add a window" });
    // Lisbon changes its clock on Sunday 2027-03-28 and Sunday 2026-10-25; the window stays at 07:00 local.
    addWindow(scope, ["Sunday"], "07:00", "09:30");
    save(scope);

    await within(scope).findByText("Time windows saved.");
    expect(puts(fetchMock)[0].body).toEqual({ time_windows: [{ days: ["sun"], start: "07:00", end: "09:30" }] });
  });

  it("test_fr_sub_04_window_rules_checked_before_sending", async () => {
    const fetchMock = notificationFetch({ timeWindows: [COMMUTE] });
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findAllByTestId("time-window");
    const added = addWindow(scope, [], "08:00", "09:00");
    save(scope);
    expect(within(scope).getByRole("alert")).toHaveTextContent("Window 2: choose at least one day.");

    fireEvent.click(within(added).getByRole("checkbox", { name: "Wednesday" }));
    type(within(added).getByLabelText("End"), "");
    save(scope);
    expect(within(scope).getByRole("alert")).toHaveTextContent("Window 2: set a start and an end time.");
    expect(puts(fetchMock)).toHaveLength(0);
  });

  it("test_fr_sub_04_at_most_ten_windows", async () => {
    const nine = Array.from({ length: 9 }, () => ({ ...COMMUTE }));
    const fetchMock = notificationFetch({ timeWindows: nine });
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findAllByTestId("time-window");
    const add = within(scope).getByRole("button", { name: "Add a window" });
    expect(add).toBeEnabled();
    expect(within(scope).queryByText("You can have at most 10 windows.")).not.toBeInTheDocument();

    addWindow(scope, ["Monday"], "12:00", "13:00");
    expect(windows(scope)).toHaveLength(10);
    expect(add).toBeDisabled();
    expect(within(scope).getByText("You can have at most 10 windows.")).toBeInTheDocument();
  });

  it("test_nfr_sec_08_refused_windows_keep_input", async () => {
    const fetchMock = notificationFetch({}, (url, init) =>
      url.pathname === WINDOWS_PATH && init?.method === "PUT"
        ? new Response(
            JSON.stringify({
              error: { code: "VALIDATION_ERROR", message: "time_windows[0].start is not HH:MM.", correlation_id: "cid-400" },
            }),
            { status: 400 }
          )
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findByRole("button", { name: "Add a window" });
    addWindow(scope, ["Tuesday"], "06:15", "08:45");
    save(scope);

    const alert = await within(scope).findByRole("alert");
    expect(alert).toHaveTextContent("Notifications did not accept these windows: time_windows[0].start is not HH:MM.");
    // The same body would be refused again, so there is nothing to retry.
    expect(within(alert).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    const [kept] = windows(scope);
    expect(within(kept).getByRole("checkbox", { name: "Tuesday" })).toBeChecked();
    expect(within(kept).getByLabelText("Start")).toHaveValue("06:15");
    expect(within(kept).getByLabelText("End")).toHaveValue("08:45");
    expect(fetchMock.store.timeWindows).toEqual([]);
  });

  it("test_fr_sub_04_edit_clears_previous_save_error", async () => {
    let answer: () => Response = () => errorResponse("VALIDATION_ERROR", 400, "cid-400");
    const fetchMock = notificationFetch({}, (url, init) =>
      url.pathname === WINDOWS_PATH && init?.method === "PUT" ? answer() : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findByRole("button", { name: "Add a window" });
    const added = addWindow(scope, ["Tuesday"], "06:15", "08:45");
    save(scope);
    expect(await within(scope).findByRole("alert")).toHaveTextContent("Notifications did not accept these windows");

    // Fixing the input makes the refusal of the old list stale.
    type(within(added).getByLabelText("End"), "09:00");
    expect(within(scope).queryByRole("alert")).not.toBeInTheDocument();

    // Breaking a rule needs an edit, which clears the service error, so only the rule is shown.
    answer = () => errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-503");
    save(scope);
    expect(await within(scope).findByRole("alert")).toHaveTextContent("cid-503");
    fireEvent.click(within(added).getByRole("checkbox", { name: "Tuesday" }));
    save(scope);
    const alerts = within(scope).getAllByRole("alert");
    expect(alerts).toHaveLength(1);
    expect(alerts[0]).toHaveTextContent("Window 1: choose at least one day.");
  });

  it("test_nfr_usa_04_window_sentences_in_portuguese", async () => {
    renderAt("/subscriptions", notificationFetch({ timeWindows: [SATURDAY_NIGHT, COMMUTE] }), passenger);

    const scope = await section();
    await within(scope).findAllByTestId("time-window");
    switchToPortuguese();

    const spans = within(scope).getAllByTestId("window-span");
    expect(spans.map((span) => span.textContent)).toEqual([
      "Das 22:00 às 02:00 do dia seguinte",
      "Das 07:00 às 09:30",
    ]);
    expect(within(scope).getByRole("group", { name: "Janela 2" })).toBeInTheDocument();
    expect(within(scope).getByRole("button", { name: "Remover janela 1" })).toBeInTheDocument();
  });

  it("test_nfr_avl_03_windows_unavailable_keeps_subscriptions", async () => {
    let down = true;
    const fetchMock = notificationFetch({ subscriptions: [{ ...SUB_LINE }], timeWindows: [COMMUTE] }, (url) =>
      down && url.pathname === WINDOWS_PATH ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-windows") : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    const alert = await within(scope).findByRole("alert");
    expect(alert).toHaveTextContent("cid-windows");
    // The subscriptions and the event types do not depend on the windows.
    expect(await screen.findAllByTestId("subscription")).toHaveLength(1);
    expect(await screen.findByRole("checkbox", { name: "Delay" })).toBeChecked();

    down = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await within(scope).findAllByTestId("time-window")).toHaveLength(1);
  });

  it("test_nfr_com_06_failed_windows_save_repeats_same_body", async () => {
    let fail = true;
    const fetchMock = notificationFetch({ timeWindows: [COMMUTE] }, (url, init) =>
      fail && url.pathname === WINDOWS_PATH && init?.method === "PUT"
        ? errorResponse("DEPENDENCY_UNAVAILABLE", 503, "cid-save")
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    await within(scope).findAllByTestId("time-window");
    addWindow(scope, ["Saturday"], "22:00", "02:00");
    save(scope);
    const alert = await within(scope).findByRole("alert");
    expect(alert).toHaveTextContent("cid-save");

    fail = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await within(scope).findByText("Time windows saved.");
    // PUT replaces the whole list, so repeating the same body stores the list once.
    const bodies = puts(fetchMock).map((put) => put.body);
    expect(bodies).toEqual([bodies[0], bodies[0]]);
    expect(fetchMock.store.timeWindows).toEqual([COMMUTE, SATURDAY_NIGHT]);
  });

  it("test_fr_sub_04_windows_disabled_while_saving", async () => {
    let answer: () => void = () => undefined;
    const base = notificationFetch({ timeWindows: [COMMUTE] });
    const fetchMock = Object.assign(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input));
        if (url.pathname === WINDOWS_PATH && init?.method === "PUT") {
          await new Promise<void>((resolve) => (answer = resolve));
        }
        return base(input, init);
      },
      { mock: base.mock, store: base.store }
    ) as unknown as NotificationFetch;
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    const [first] = await within(scope).findAllByTestId("time-window");
    const monday = within(first).getByRole("checkbox", { name: "Monday" });
    fireEvent.click(monday);
    save(scope);

    // A change typed now would be overwritten by the answer, so nothing can be changed.
    await waitFor(() => expect(monday).toBeDisabled());
    expect(within(first).getByLabelText("Start")).toBeDisabled();
    expect(within(scope).getByRole("button", { name: "Remove window 1" })).toBeDisabled();
    expect(within(scope).getByRole("button", { name: "Add a window" })).toBeDisabled();
    expect(within(scope).getByRole("button", { name: "Save windows" })).toBeDisabled();

    answer();
    await within(scope).findByText("Time windows saved.");
    expect(monday).toBeEnabled();
    expect(monday).not.toBeChecked();
  });

  it("test_nfr_sec_01_windows_read_401_keeps_session_save_401_expires", async () => {
    let rejectRead = true;
    const fetchMock = notificationFetch({}, (url, init) =>
      url.pathname === WINDOWS_PATH && (init?.method === "PUT" || rejectRead)
        ? errorResponse("AUTHENTICATION_REQUIRED", 401)
        : undefined
    );
    renderAt("/subscriptions", fetchMock, passenger);

    const scope = await section();
    const alert = await within(scope).findByRole("alert");
    expect(alert).toHaveTextContent("Notifications could not confirm your sign-in.");
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBe(passenger);

    rejectRead = false;
    fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    await within(scope).findByRole("button", { name: "Add a window" });
    addWindow(scope, ["Monday"], "07:00", "08:00");
    save(scope);

    expect(await screen.findByText(/Your session has expired/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SESSION_STORAGE_KEY)).toBeNull();
  });
});
