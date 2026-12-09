# Design

## Context

See `proposal.md` for the motivation. Notification's windows are a list of `{days, start, end}` on the Lisbon wall clock, read with `GET` and replaced as a whole with `PUT /api/v1/notification-preferences/time-windows` (`contracts/openapi/notification-v1.yaml`, `TimeWindow`). The subscriptions screen already shows the event types of interest with the same read-then-replace pattern (`PreferencesSection` in `web/src/notifications/SubscriptionsPage.tsx`).

## Goals / Non-Goals

**Goals:**
- A passenger reads, adds, changes and removes their windows, and saves them, from the browser.
- The screen sends only lists the contract accepts, and keeps the passenger's input when Notification refuses one.

**Non-Goals:**
- Showing which notifications are held. Held notifications appear in the history at their `delivered_at`, so the history screen needs no change.
- Reordering windows. Notification keeps the order sent, but the order has no effect on delivery.
- Templates such as "weekdays only". The day checkboxes cover them in one step each.

## Decisions

### TD-001: A section on the subscriptions screen, below the event types

Serves FR-SUB-04, NFR-USA-01.

The windows are a notification preference, next to the event types of interest. The section uses the same `NotificationClient`, token and error handling as `PreferencesSection`, and fails on its own: a failed windows read leaves the subscriptions and the event types usable (NFR-AVL-03).

- Rejected: a screen of its own. It adds a route and a menu entry for one list, and splits the preferences across two places.
- Rejected: one save button for the event types and the windows. They are two resources with two `PUT`s, so one button would need two results and a partial failure state.

### TD-002: Edit a local draft, save the whole list

Serves FR-SUB-04, NFR-COM-06.

The section copies the stored list into a draft. Adding, changing and removing windows changes only the draft; "Save windows" sends the whole draft with `PUT`, as the contract replaces the whole list. The answer replaces the draft, so the screen shows what Notification stored. Days are sent in the contract's order (`mon` to `sun`), whatever order they were ticked in, so the same choice always sends the same body.

- Rejected: a `PUT` after every change. A passenger building a list of three windows would send three lists, and a failure in the middle would leave a list they never chose.

### TD-003: Check the contract's rules before sending; show Notification's message for a 400

Serves FR-SUB-04, NFR-SEC-08.

- Each window has one checkbox per day and two `<input type="time">` fields, which only produce `HH:MM` values from `00:00` to `23:59`.
- A window without days, or with an empty time, is named in an alert and nothing is sent.
- "Add a window" is disabled at 10 windows, and the section says 10 is the most.
- A `400` with code `VALIDATION_ERROR` shows a translated sentence with Notification's `message`, keeps the draft and offers no retry, since the same body would be refused again. The screen branches on the code, never on the message.

Notification checks every rule again (Invariant 2), so a rule missed here still changes nothing.

- Rejected: free-text time fields. They would need parsing for `7:00`, `24:00` and `07:00:00`, which the time input never produces.

### TD-004: Explain windows past midnight and whole days on each window

Serves FR-SUB-04, NFR-DAT-03.

Under each window, the section says in words when it applies: "until 02:00 the next day" when the end is before the start, and "all day" when they are equal. The days ticked are the days the window starts, as the contract defines. The times are sent as typed, with no conversion to UTC, because the contract reads them on the Lisbon wall clock: a window from `07:00` stays at `07:00` on both sides of a clock change.

- Rejected: converting to UTC in the browser. The contract has no UTC times for windows, and a fixed offset would move the window by an hour at each clock change.

### TD-005: Failure handling follows the event types section

Serves NFR-COM-05, NFR-COM-06, NFR-SEC-01.

| Interaction | Mechanism | Timeout and retries | Dependency down | Duplicates |
|---|---|---|---|---|
| Read the windows | Synchronous REST, `GET`, passenger token | The client's consultation profile | Translated message with the `correlation_id` and a retry; the rest of the screen stays usable | Not applicable |
| Replace the windows | Synchronous REST, `PUT`, passenger token | 1 s (`NOTIFICATION_WRITE_TIMEOUT_MS`), no automatic retry | Translated message with the `correlation_id` and a retry that sends the same body | `PUT` replaces the whole list, so a repeat stores the same list (NFR-COM-06) |

The form is disabled while a save is in flight, so an answer never overwrites a change typed during the save. A `401` on the read says Notification could not confirm the sign-in, with a retry. A `401` on the save ends the session, as the event types section does. Visitors and staff see no section and send no request; Notification answers `403` to staff anyway.

Synchronous REST because the passenger waits for the answer, and it is the only path from web to Notification (NFR-COM-04).

No data is owned by web: the windows live in Notification's database, under its retention policy.

## Risks / Trade-offs

- A passenger with unsaved changes who leaves the screen loses them. The save button is next to the list, and the section says when the draft differs from what is stored.

## Migration Plan

None. Web-only; rolling back is redeploying the previous web image.
