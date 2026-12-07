# Proposal

## Why

Passengers can subscribe and choose event types of interest (`add-subscriptions-and-preferences`, #41), but
notification has nowhere to keep the notifications it delivers and no way to show them. Under ADR-006 a
notification is delivered by storing it for the passenger's account, and web shows it by reading
notification's REST API, so this store and its read API are what "delivered" and "shown in the web app" mean.
The web notification screen (#60) needs this contract, and the delivery feature (#44) needs the table to write
to. Neither depends on the matching decision that #43 still has to make with the core owner. This change
implements issue #45 (FEAT-NOT-06) and the `notifications` table of #40.

This change builds on `add-subscriptions-and-preferences` (token verification, database `connect`, the
notification contract) and on ADR-006 (`adopt-in-app-notifications`). Both must merge first. FR-NOT-03 is
covered here only by its database guarantee. The delivery behaviour that relies on it is #44's.

Requirements: FR-NOT-06 (Should), FR-HIS-01 (Must), FR-NOT-03 (Must), NFR-SEC-01 (Must), NFR-SEC-08 (Must),
NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-DEP-08 (Should)

## What Changes

- Passenger endpoints in notification, both requiring a valid access token with role `passenger`:
  - `GET /api/v1/notifications`: the passenger's own notifications, newest first, in pages linked by an
    opaque cursor (`{items, next_cursor}`, `limit` 1 to 100, default 20), the same paging shape as core's trip
    list.
  - `GET /api/v1/notifications/{notification_id}`: one notification. Another passenger's notification is
    answered exactly like a missing one (`404 NOTIFICATION_NOT_FOUND`).
- Each notification carries its event type of interest (`delay`, `cancellation`, `diversion`,
  `schedule_change`), the core event type that caused it, when the change occurred, when it was delivered
  (`delivered_at`), and the snapshot of the line, stop, trip, schedule or disruption as core published it with
  the change. Web turns these into text from its translation files. Notification stores no user-facing text.
- Migration `004_notifications` adds the `notifications` table: one row per account and core event, enforced
  by a unique constraint (FR-NOT-03), and history that the application role cannot update (FR-HIS-01).
- `contracts/openapi/notification-v1.yaml` describes the two operations, with contract tests. The snapshot
  schemas are core's existing v1 data schemas, referenced and not copied.
- No component writes notifications yet. #44 inserts them, and until then tests insert rows directly.

## Capabilities

### New Capabilities

- `notifications`: the notifications delivered to each passenger, kept as their history and read through the
  passenger API (FR-NOT-06, and FR-HIS-01 for notification's own data). Matching (#43) and delivery (#44)
  will add their requirements to this capability.

### Modified Capabilities

None. `subscriptions` is unchanged. This change only moves its request helpers into a module that both
capabilities use, without changing behaviour.

## Impact

- **notification** (owner of `notifications`): new package `notification/notifications/` (handler, service,
  repository), request helpers shared with `notification/subscriptions/` moved into
  `notification/api_support.py`, blueprint wiring in `create_app`, migration
  `notification/migrations/004_notifications.sql` with its rollback, and unit and integration tests.
- **web**: no change now. #60 builds the notification list on this contract, so the web owner reviews it.
- **core**: no change and no runtime interaction. Notification's contract references core's v1 data schemas
  (`trip-event-data`, `disruption`, `schedule-summary`, `line`, `stop`), so a breaking change to one of them
  now also needs a new notification API version. The core owner is asked to review that coupling.
- **ticketing**: no change.
- **contracts/**: `contracts/openapi/notification-v1.yaml` gains two operations and the schemas `Notification`
  and `NotificationPage`. `contracts/README.md` lists the new operations. No event or token schema changes.
- **Events**: none produced or consumed. Deleting an account's notifications on `core.account.deleted`
  (ADR-006) belongs to the consumer feature #42, together with subscriptions and preferences.
- **Migrations**: `004_notifications`, additive. The previous release keeps working against it.
- **Tests**: unit tests (input validation, cursor, service paging), integration tests against a real
  PostgreSQL (endpoints, paging, constraints, privileges, migrations), and contract tests (document, examples,
  every response of both operations).
- **Deployment configuration**: none. Compose and CI already provide everything the endpoints need, and
  `notification-migrate` applies the new migration.
- **Documents**: `docs/notification.md` (endpoints, notification content, retention of `notifications`).
