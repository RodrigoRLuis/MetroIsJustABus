# Proposal

## Why

Issue #134 asks for the passenger screen that sets notification time windows. Since #46 (`add-notification-time-windows`), Notification holds a passenger's notifications outside their windows, but only the API can set the windows: the web app has no screen for them. Notification serves both operations on `main` (`getNotificationTimeWindows` and `replaceNotificationTimeWindows`, `x-implemented: true`). This change closes the deferred claim "Web screen for the windows" of that change.

Requirements: FR-SUB-04 (Could), NFR-SEC-01 (Must), NFR-SEC-08 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-AVL-03 (Should), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Add `getTimeWindows` and `replaceTimeWindows` to `NotificationClient` (`web/src/api/notification.ts`). The write keeps the existing profile: 1 s and no automatic retry.
- Add a "When to notify me" section to the subscriptions screen, below the notification preferences:
  - show the stored windows, or that notifications arrive at any time when there are none;
  - add, change and remove windows, each with its days, a start and an end, then save the whole list;
  - say when a window passes midnight ("until 02:00 the next day") and when it lasts the whole day.
- Check the contract's rules in the browser before sending: at least one day, times from `00:00` to `23:59`, at most 10 windows. A `400 VALIDATION_ERROR` shows Notification's message and keeps what the passenger typed.
- Add `en` and `pt` translations, styles and Vitest tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `subscriptions`: adds the passenger web section for notification time windows (FR-SUB-04).

## Impact

- **Owning component**: `web` owns the requirement added here: `web/src/api/notification.ts`, `web/src/notifications/`, `web/src/i18n/` and `web/src/styles.css`. Notification owns FR-SUB and serves the data.
- **Contracts**: consumes `contracts/openapi/notification-v1.yaml`, with no contract change: `GET` and `PUT /api/v1/notification-preferences/time-windows`.
- **Other components**: none. There is no event, migration or new communication path. `web/nginx.conf` already proxies `/api/notification/`.
- **Tests**: Vitest unit tests (`web/src/api/notification.test.ts`) and component tests (`web/src/notifications/timeWindows.test.tsx`) against a contract-shaped fetch double. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
