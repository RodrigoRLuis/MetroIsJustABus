# Proposal

## Why

Notification stores each passenger's in-app notifications and lists them as their history (#84), but nothing
records whether the passenger has seen one. The web shell redesign (#162) shows a bell with the number of unread
notifications, and clears it when the passenger opens the list. Without a read state on the server, web could
only guess from the browser, and the badge would not follow the passenger across devices or sessions. This change
implements issue #164 (FEAT-NOT-06).

No requirement in `requirements.md` names a read state. Issue #164 traces it to FR-NOT-02 (notifications are
stored for the account and shown in the web app) and FR-NOT-06 (the history in the web app). This change does
not add a requirement ID.

The notification owner decided two points on 2026-12-10:

- The read state is a nullable `read_at` column on `notifications`. The application role may update that column
  and no other, so a notification's content stays unchanged.
- "Read up to" never reaches past the present: an instant in the future counts as now, so a notification held for
  a time window stays unread.

Requirements: FR-NOT-02 (Must), FR-NOT-06 (Should), FR-HIS-01 (Must), NFR-SEC-01 (Must), NFR-SEC-08 (Must),
NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-COM-08 (Should),
NFR-PRF-01 (Should), NFR-DEP-08 (Should)

## What Changes

- Each notification has a `read_at`: a UTC instant, null while unread.
  - A newly delivered notification is unread.
  - When the migration runs, notifications already delivered become read, so passengers don't get a badge for
    their whole history.
  - Notifications still held for a time window stay unread.
- A passenger marks one of their notifications read with `POST /api/v1/notifications/{notification_id}/read`. The
  answer is `200` with the notification.
- A passenger marks all their notifications read up to an instant with `POST /api/v1/notifications/read` and
  `{"up_to": "<UTC instant>"}`.
  - The call marks every unread notification delivered at or before `up_to`, and none after it.
  - An `up_to` in the future counts as now.
  - The answer is `200` with the unread count that remains.
- Both marks are idempotent. Marking a read notification again answers success and keeps the first `read_at`.
- `GET /api/v1/notifications/unread-count` answers `{"unread": n}`: the passenger's delivered notifications
  that are unread. It is cheap enough for the web to poll.
- `GET /api/v1/notifications` and `GET /api/v1/notifications/{notification_id}` return `read_at` on each
  notification.
- The new endpoints follow the rules of the existing history endpoints:
  - passengers only;
  - only their own notifications: another passenger's id or a held notification answers `404`;
  - `503 DEPENDENCY_UNAVAILABLE` when the database is down.
- History stays append-only for content: the database still refuses any update of a notification's fields
  other than `read_at`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `notifications`:
  - a notification gains a read state, and passengers can mark notifications read, one at a time or up to an
    instant;
  - the unread count;
  - the retention requirement allows `read_at` to be set and keeps the rest unchanged;
  - the authentication, database-unavailable and contract requirements cover the new endpoints;
  - `read_at` joins the content and the UTC instants.

## Impact

- **notification**, owner of `notifications`:
  - the `read_at` column, its backfill and its grant;
  - the mark-read, mark-read-up-to and unread-count endpoints;
  - `read_at` in the list and in the read by id.
- **web** (owner: web owner, #162): consumes the new operations and `read_at` in its own change. This change does
  not touch web code. The web owner reviews the contract before it is merged.
- **core, ticketing**: no change.
- **contracts/**: `contracts/openapi/notification-v1.yaml` gains:
  - `markNotificationRead`, `markNotificationsRead` and `getUnreadNotificationCount`, with `x-consumers: [web]`;
  - the `MarkNotificationsRead` and `UnreadNotificationCount` schemas;
  - a nullable `read_at` on `Notification`, and wording that a notification's content never changes.
- **Events**: no new or changed event.
- **Migrations**: `notification/migrations/007_read_state.sql` and its rollback. The column is nullable and the
  previous release names its columns, so the previous release keeps working on the migrated database.
- **Tests**:
  - unit tests of the service and the endpoints, including validation and authorization;
  - contract tests;
  - integration tests of the schema and the grant, the backfill, the marks (including duplicate and concurrent
    marks), the count and held notifications, against real PostgreSQL;
  - the migration tests of `tests/integration/test_migrations.py`, which apply and roll back every migration.
- **Documents**: `docs/notification.md`.
- **Deployment**: no configuration change. To roll back, redeploy the previous image, then run the rollback, which
  drops the read state.
