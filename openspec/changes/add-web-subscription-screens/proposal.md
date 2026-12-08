# Proposal

## Why

Issue #60 (FEAT-WEB-05) asks for the passenger screens of the notification capability: subscribing to a line, a stop or a trip, listing, pausing, resuming and removing subscriptions, setting notification preferences, and reading the notification history with its delivery status, with each notification's text built from translation files and the event data. The `/subscriptions` screen is a placeholder today. Notification specifies and serves every operation these screens need in `contracts/openapi/notification-v1.yaml` (#81 and #84). A notification failure must not affect the rest of the app (NFR-AVL-01, Invariant 7).

Requirements: FR-SUB-01 (Must), FR-SUB-02 (Must), FR-SUB-03 (Must), FR-NOT-02 (Must), FR-NOT-06 (Should), NFR-AVL-01 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Add a typed `NotificationClient` (`web/src/api/notification.ts`) for the passenger operations of `notification-v1.yaml`: list, create, pause or resume and remove subscriptions, read and replace preferences, and list notifications by page. `BackendClient` gains `put`.
- Add a "Follow" control to the line, stop and trip screens for signed-in passengers, showing whether the passenger follows the item and letting them follow it, pause, resume or stop following.
- Replace the `/subscriptions` placeholder with the passenger's subscriptions, named from core's lines, stops and trips, with pause, resume and remove, and the notification preferences (the event types of interest).
- Add a `/notifications` screen with the notification history, newest first, in pages, each notification shown as a translated sentence chosen by its `change_type`, with details from its snapshot and its delivery time.
- Keep every other screen working when Notification is down: only the notification parts show a message with a retry.
- Add `en`/`pt` translations, styles and Vitest tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `subscriptions`: adds the passenger web screens for subscribing, managing subscriptions and setting preferences (FR-SUB-01 to FR-SUB-03).
- `notifications`: adds the passenger web screen for the notification history (FR-NOT-02, FR-NOT-06).

## Impact

- **Owning component**: `web` owns the requirements added here (`web/src/api/`, `web/src/notifications/`, `web/src/consultation/LinePage.tsx`, `StopPage.tsx`, `TripPage.tsx`, `web/src/App.tsx`, `web/src/i18n/`, `web/src/styles.css`). FR-SUB and FR-NOT belong to notification, which serves the data.
- **Contracts**: consumes `contracts/openapi/notification-v1.yaml` (`GET`/`POST /api/v1/subscriptions`, `PATCH`/`DELETE /api/v1/subscriptions/{subscription_id}`, `GET`/`PUT /api/v1/notification-preferences`, `GET /api/v1/notifications`) and core's public reads in `core-v1.yaml` to name lines, stops and trips. No contract change.
- **Other components**: none. No event, migration or new communication path. `web/nginx.conf` already proxies `/api/notification/`.
- **Tests**: Vitest unit tests (`web/src/api/notification.test.ts`) and component tests (`web/src/notifications/*.test.tsx`) against contract-shaped fetch doubles. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
