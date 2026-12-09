# Proposal

## Why

Issue #130 is a follow-up of #129 (`add-notification-matching-and-delivery`). Since #129, notification sets a `core.trip.reinstated` notification's `event_type` from the trip snapshot's `status` (TD-003 of that change):
- **`cancellation`:** the status is `cancelled`. A schedule brought the trip back inside an open cancellation, so it still does not run.
- **`schedule_change`:** any other status. The trip runs again after its schedule had withdrawn it.

The web history screen (#118) shows "A cancelled trip you follow runs again." for every `core.trip.reinstated`. That is wrong in the first case and inaccurate in the second. #129's `review.md` defers "Web's text for the changed event types" to this issue.

Requirements: FR-NOT-02 (Must), FR-NOT-06 (Should), NFR-MNT-02 (Must), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- The history screen picks the sentence for `core.trip.reinstated` from the notification's `event_type`:
  - `cancellation` says the trip is back in the schedule but stays cancelled;
  - any other `event_type` says the trip runs again.
- Add the cancelled-case text in `en` and `pt`, and correct the runs-again text in both.
- Keep the sentence for `core.trip.updated`. Notification no longer delivers it, but the contract keeps the value, and notifications delivered before #129 may still carry it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `notifications`: the web history screen's sentence for `core.trip.reinstated` follows `event_type` (FR-NOT-02, FR-NOT-06).

## Impact

- **Owning component**: `web` owns the requirement changed here (`web/src/notifications/NotificationsPage.tsx`, `web/src/i18n/`). Notification serves the data.
- **Contracts**: consumes `event_type` and `change_type` of `GET /api/v1/notifications` in `contracts/openapi/notification-v1.yaml`. No contract change.
- **Other components**: none. No event, migration or new path.
- **Tests**: a Vitest component test in `web/src/notifications/history.test.tsx`.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
