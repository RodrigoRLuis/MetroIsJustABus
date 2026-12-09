# Proposal

## Why

Passengers choose which event types they hear about (#81), and notification delivers every relevant change to their
in-app history as soon as it consumes it (#129). FR-SUB-04 asks that passengers can also restrict notifications to
time windows. For example, someone who travels on weekday mornings may not want their history to fill at night or on
weekends. This change implements issue #46 (FEAT-NOT-07).

The notification owner decided two points on 2026-12-09:

- A change outside a passenger's windows is held, not dropped, and becomes visible when the next window opens.
  Dropping it would hide a cancellation made at 06:30 from someone whose window starts at 07:00.
- A window names days of the week, a start and an end, in Lisbon's local time.

Requirements: FR-SUB-04 (Could), NFR-DAT-03 (Must), FR-NOT-02 (Must), FR-NOT-03 (Must), FR-NOT-06 (Should),
NFR-PRF-03 (Should), NFR-SEC-01 (Must), NFR-SEC-06 (Must), NFR-SEC-08 (Must), NFR-COM-03 (Must), NFR-DAT-01 (Must),
FR-ACC-05 (Could), NFR-OBS-01 (Must)

## What Changes

- A passenger reads and replaces their time windows with `GET` and
  `PUT /api/v1/notification-preferences/time-windows`.
  - A window has days of the week and a start and an end in `HH:MM`, in Lisbon's local time.
  - A window whose end is before its start passes midnight. A window whose start equals its end lasts 24 hours.
  - A passenger can have up to 10 windows, and they may overlap.
  - No windows, the default, means no restriction.
- When the worker delivers a change, each matched passenger's windows decide when the notification is delivered:
  - inside a window, it is delivered at once;
  - otherwise, it is delivered when the next window opens.

  In both cases the notification is stored right away, in the event's transaction as today, with that
  `delivered_at`.
- The history lists and reads only delivered notifications. A held notification appears, newest first, when its
  `delivered_at` comes. Until then, reading it by id answers `404`, as for an unknown id.
- Windows follow the wall clock across daylight-saving changes:
  - On the spring change, a window that would start in the skipped hour opens when the clocks jump.
  - On the autumn change, the repeated hour is inside a window that covers it both times.
- Deleting an account also deletes its windows.
- `GET` and `PUT /api/v1/notification-preferences` stay as they are, so the web's preferences screen keeps working
  without any change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `subscriptions`: the passenger's notification preferences gain time windows.
- `notifications`:
  - a notification is held until the passenger's next window;
  - the history shows only delivered notifications;
  - the 60 s delivery target applies when no window holds the notification;
  - the windows are deleted with the account.

## Impact

- **notification**, owner of both capabilities:
  - the `notification_time_windows` table;
  - the windows endpoints;
  - the window rules, which decide whether a moment is inside a window and when the next one opens;
  - delivery with a delivery time for each passenger;
  - the history filter;
  - account deletion.
- **core, ticketing**: no change.
- **web**: no change in this change. The preferences screen keeps working. A screen to set the windows is a
  follow-up for the web owner, in a new issue. Until it exists, the windows can be set only through the API.
- **contracts/**: `contracts/openapi/notification-v1.yaml` gains:
  - `getNotificationTimeWindows` and `replaceNotificationTimeWindows`;
  - the `TimeWindow` and `NotificationTimeWindows` schemas;
  - descriptions of `delivered_at` and of the history that explain held notifications.

  All of these are additions.
- **Events**: no new or changed event. Notification consumes the same 19 event types.
- **Migrations**: `notification/migrations/006_time_windows.sql` and its rollback. The migration is additive, and
  the previous release ignores the new table.
- **Tests**:
  - unit tests of the window rules, including both daylight-saving days and windows past midnight, checked against
    a minute-by-minute scan;
  - endpoint, validation and authorization tests;
  - contract tests;
  - integration tests of held delivery, of the history and of account deletion, against real PostgreSQL and
    RabbitMQ.
- **Documents**: `docs/notification.md`.
- **Deployment**: no configuration change. To roll back, redeploy the previous image, then roll back the migration.
  The previous release does not filter by `delivered_at`, so notifications still held would then show at once with
  a future `delivered_at`.
