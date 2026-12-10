# Design

## Context

- History today (#84, `add-notification-history`):
  - `notifications` holds one row per account and core event. The list is ordered by `delivered_at` and then id,
    newest first, with an opaque cursor, served by the index `(account_id, delivered_at DESC, id DESC)`.
  - Migration `004_notifications.sql` revokes `UPDATE` on `notifications` from `notification_app`, so a
    notification never changes after it is stored (TD-004 of that change). Its TD-002 rejected a read state
    because no requirement asked for one, and noted that a later read marker "would be its own table".
  - The repository names its columns in every `SELECT`. The worker's `INSERT` names its columns too, and leaves
    `delivered_at` to its default or sets it to the next time window (`add-notification-time-windows` TD-006).
- Held notifications (`add-notification-time-windows` TD-007): a notification is visible from its
  `delivered_at`, compared with the database's `now()`. Until then, the list skips it and the read by id answers
  `404`.
- The API verifies the passenger token first, then validates every input, and only then opens the database, with a
  150 ms statement timeout. A database failure answers `503 DEPENDENCY_UNAVAILABLE`.
- Migrations run with yoyo as the migration user, one transaction per migration, before the new image starts
  (ADR-004).
- #164 asks for the read state; #162 consumes it for the bell badge. The owner decisions of 2026-12-10 are in
  proposal.md.

## Goals / Non-Goals

Goals:

- A server-side read state per notification that follows the passenger across devices (FR-NOT-02, FR-NOT-06).
- An unread count cheap enough to poll (NFR-PRF-01).
- A notification's content stays unchanged, enforced by the database as before (FR-HIS-01).
- Existing passengers start with no unread badge.

Non-Goals:

- Marking a notification unread again. #164 does not ask for it, and it would make `read_at` rewritable.
- An `unread=true` filter on the list. #164 calls it optional; it can be added later without changing anything
  here.
- Pushing the count to the browser. Web polls it, as invariant 8 expects of every live view.
- The web side: the badge, when to poll and when to mark read belong to #162.

## Decisions

### TD-001: The read state is a nullable column with its own update grant

Serves: FR-NOT-02, FR-NOT-06, FR-HIS-01, NFR-DAT-01.

Migration `007_read_state.sql`:

```sql
ALTER TABLE notifications ADD COLUMN read_at TIMESTAMPTZ NULL;
ALTER TABLE notifications ADD CONSTRAINT notifications_read_after_delivery
    CHECK (read_at IS NULL OR read_at >= delivered_at);
GRANT UPDATE (read_at) ON notifications TO notification_app;
```

The table-level `REVOKE UPDATE` of migration 004 stays. PostgreSQL checks `UPDATE` per column, so the app role can
set `read_at` and nothing else. Any attempt to change `snapshot`, `delivered_at` or another column still fails
with `insufficient_privilege`. This keeps the intent of history TD-004 (content never changes, enforced by the
database) and narrows it: the only mutable field is the read state, which is not part of the history.

Alternatives rejected:

- **A `notification_reads (notification_id, read_at)` table**, as history TD-002 anticipated.
  - The count and the list would need a join or an anti-join on every call.
  - Account deletion would need one more delete in its transaction.
  - It keeps `notifications` free of any `UPDATE`, but the column grant gives the same guarantee for the content.
- **A watermark per passenger (`last_read_at`).** It serves "read up to" well, but it cannot mark one notification
  read without marking every older one.
- **A trigger that refuses changes to other columns, or a second write of `read_at`.** History TD-004 rejected a
  trigger for the same rule: more code, and it would also block an authorised data repair by the migration user.
  The column grant covers the content. Keeping `read_at` written once is left to the code (TD-004 below).

### TD-002: History delivered before the migration starts read

Serves: FR-NOT-06, NFR-DEP-08, NFR-DAT-01.

In the same migration, after the column is added:

```sql
UPDATE notifications SET read_at = now() WHERE delivered_at <= now();
```

- Every notification the passenger could already see becomes read, so nobody opens the new web shell to a badge
  for their whole history (#164).
- A notification still held for a time window has a future `delivered_at` and stays unread. It arrives later like
  any new notification.
- `read_at` of these rows is the migration's time. It says when the system marked them, and does not claim that
  the passenger read them when they arrived.
- The migration runs in one transaction, so it either adds the column and marks the history, or does neither.

Alternatives rejected:

- **`read_at = delivered_at`.** It would record a read time the passenger never had.
- **Leave everything unread.** #164 rules it out.
- **A separate script run once by hand.** NFR-DEP-08 asks for automated migrations, and a forgotten script would
  show every passenger a full badge.

### TD-003: Three endpoints next to the history

Serves: FR-NOT-06, NFR-COM-03, NFR-SEC-01.

| Operation | `operationId` | Answer |
|---|---|---|
| `POST /api/v1/notifications/{notification_id}/read` | `markNotificationRead` | `200` with the `Notification` |
| `POST /api/v1/notifications/read` `{"up_to": "<UTC instant>"}` | `markNotificationsRead` | `200` with `{"unread": n}` |
| `GET /api/v1/notifications/unread-count` | `getUnreadNotificationCount` | `200` with `{"unread": n}` |

- All three take only role `passenger` and verify the token before anything else.
- They carry `x-feature: FEAT-NOT-06` and `x-consumers: [web]`.
- They start with `x-implemented: false`, and switch to `true` with the code (TD-007).
- `POST .../{notification_id}/read` returns the whole notification, so web can replace the item in its list
  without another `GET`.
- `POST /api/v1/notifications/read` returns the count that remains, so web can update the badge from the same
  answer.
- The static segments `read` and `unread-count` take precedence over `{notification_id}`:
  - OpenAPI matches concrete paths first;
  - Flask's router ranks static parts above converters.

  A test checks that `GET /api/v1/notifications/unread-count` is not parsed as a notification id.

Alternatives rejected:

- **`PATCH /api/v1/notifications/{notification_id}` with `{"read": true}`.**
  - It presents the notification as editable.
  - It invites `{"read": false}`, a non-goal.
- **Marking a list of ids.**
  - Web would need one call per page it shows.
  - Each foreign id would need its own `404`.

  An instant covers everything the passenger has seen in one call.
- **"Mark all read" without `up_to`.** A notification delivered between the list and the call would be marked
  read without being shown. `up_to` bounds the call to what the client displayed.
- **`unread_count` on the list page.** The bell is on every screen, so polling would load a page of
  notifications each time.

### TD-004: Marks are single conditional updates

Serves: NFR-COM-06, NFR-SEC-01, NFR-DAT-03.

Mark one notification, in one transaction:

```sql
UPDATE notifications SET read_at = now()
 WHERE id = %s AND account_id = %s AND delivered_at <= now() AND read_at IS NULL;
-- then the existing scoped find, which adds delivered_at <= now()
```

- No row from the find means an unknown id, another account's id or a held notification: `404
  NOTIFICATION_NOT_FOUND`, and the update changed nothing.
- A notification already read fails `read_at IS NULL`, so the update skips it and the find returns its first
  `read_at`.

Mark up to an instant, in one transaction:

```sql
UPDATE notifications SET read_at = now()
 WHERE account_id = %s AND read_at IS NULL AND delivered_at <= LEAST(%s, now());
SELECT count(*) FROM notifications
 WHERE account_id = %s AND read_at IS NULL AND delivered_at <= now();
```

- `LEAST(up_to, now())` applies the owner's decision: a future `up_to` counts as now, so held notifications stay
  unread.
- Comparisons are between `timestamptz` values, so daylight-saving changes play no part. `00:30Z` and `01:30Z`
  on 2026-10-25 are different instants, although both are 01:30 in Lisbon.
- Concurrent marks of the same rows serialize on the row locks. Under READ COMMITTED, the second update re-checks
  `read_at IS NULL` after the first commits and skips those rows. Each `read_at` is therefore set once, and a
  retried request changes nothing.
- `now()` is the database's clock, the same one that decides visibility, so `read_at >= delivered_at` holds and the
  constraint of TD-001 never rejects a mark.

Alternative rejected: **`SELECT ... FOR UPDATE` and then update in the application.** It takes two round trips
for the same guarantee that one conditional update gives.

### TD-005: `up_to` is the contract's UTC instant

Serves: NFR-SEC-08, NFR-DAT-03, NFR-COM-03.

- The body must be a JSON object with exactly `up_to`. The field check moves from `subscriptions/api.py`
  (`json_object`) to `notification/api_support.py`, so both blueprints share it.
- `up_to` must match the `utc_instant` pattern of `contracts/schemas/common-v1.schema.json`: a `Z` suffix and up to
  six fractional digits. It must also be a real date and time.
- It is parsed to an aware UTC `datetime`. Microseconds are kept. Web echoes a `delivered_at` it received, which has
  microseconds, so "at or before" includes that notification exactly.
- A local time, or a time with another offset, answers `400 VALIDATION_ERROR`. A local time is ambiguous on the
  night the clocks go back, and every instant in this contract ends in `Z`.

Alternative rejected: **accept any RFC 3339 offset and convert it.** It is a second form for the same value, in a
contract that uses one everywhere else.

### TD-006: The unread count uses a partial index

Serves: NFR-PRF-01, FR-NOT-02.

The same migration adds:

```sql
CREATE INDEX notifications_account_unread_idx
    ON notifications (account_id, delivered_at) WHERE read_at IS NULL;
```

The count is `SELECT count(*) ... WHERE account_id = %s AND read_at IS NULL AND delivered_at <= now()`. That is one
range scan over the passenger's unread rows only, however long their history is. The same index serves the
update of "read up to".

- The table is small, so the index is created inside the migration's transaction, not `CONCURRENTLY`.
- An integration test seeds 10,000 notifications for one passenger, 50 of them unread. It checks that the count
  answers within NFR-PRF-01's 500 ms, and that the query plan uses this index.

Alternatives rejected:

- **A stored counter per passenger.**
  - The worker would have to update it in every delivery transaction.
  - Held notifications would make it depend on time.
- **The existing history index.** It would scan the whole history and visit each row to check `read_at`.

### TD-007: `read_at` in every response and in the contract

Serves: NFR-COM-03, NFR-COM-08, NFR-DAT-03.

- `Notification` gains `read_at`, `type: [string, "null"]`, with the `utc_instant` format and pattern, and it is
  listed in `required`. Every response then states the read state explicitly.
- The schema already has `additionalProperties: false`. Adding a property to a response does not break web, which
  reads only the fields it knows.
- Request shapes and the existing operations stay as they are.
- New schemas:
  - `MarkNotificationsRead`: `{up_to}`, with `additionalProperties: false`;
  - `UnreadNotificationCount`: `{unread}`, an integer of at least 0.
- Wording changes:
  - `Notification`'s description becomes "content kept unchanged as history; only `read_at` is set, once, when the
    passenger reads it";
  - `getNotification` drops "never changes after delivery".
- The examples gain `read_at`, one of them null.
- The repository adds `read_at` to `COLUMNS`. `notification(row)` returns it through `utc()`, or `None`.
- The route test compares the routes with the `x-implemented: true` operations. It checks that the contract and
  the code move together.

### TD-008: Layering

- `notifications/api.py`: the three routes and `parse_up_to`. It authenticates first, then validates, then opens
  the database.
- `notifications/service.py`: `mark_read`, `mark_read_up_to` and `unread_count`. The `NotificationStore` protocol
  gains the matching methods. The service raises `NotificationNotFound` for the `404`, as `get` does.
- `notifications/repository.py`: SQL only.
- No clock in Python: every time comparison uses the database's `now()`, as visibility does today.

## Cross-component interactions

- **Web to notification**, for the three new operations:
  - Synchronous HTTP, because the passenger waits for the badge to clear and the count is read on demand
    (NFR-COM-04).
  - The contract is `contracts/openapi/notification-v1.yaml`.
  - Timeouts: the server's 150 ms statement timeout, and web's own request timeout.
  - Retries: both marks are idempotent (TD-004), so web may retry them without changing the outcome
    (NFR-COM-06).
  - If notification's database is down, all three answer `503 DEPENDENCY_UNAVAILABLE` (NFR-COM-05). Web keeps
    working without the badge (invariant 7); how it shows that is #162's call.
  - Everything happens in one component and one transaction. No cross-component consistency mechanism is needed
    (NFR-COM-07).
- **Core to notification:** no change in events or delivery.

## Data

- `notifications.read_at` is owned by notification.
  - Lifecycle: null at delivery, set once by the passenger (or by the migration for history), never cleared by the
    API.
  - Retention: it lives and dies with its row. Account deletion already deletes the row, unchanged by this change
    (NFR-DAT-01).
  - It records when a passenger read something, so it is personal data. It is kept only for the badge, is not
    logged, and is not exposed to staff.
- Compatibility with the previous release (NFR-DEP-08):
  - Migration 007 adds a nullable column, a check that accepts null, a partial index and a grant.
  - The previous release names its columns in every `SELECT` and `INSERT`, so it keeps working on the migrated
    database.
  - A notification it delivers starts unread, which is correct.

## Risks / Trade-offs

- **[The app role can rewrite `read_at`, including back to null.]** A column grant cannot restrict values.
  → Only the `read_at IS NULL` guard in the code keeps the first value. Endpoint tests check that a second mark
  leaves it unchanged, and no code path sets it to null.
- **[A late commit with an earlier `delivered_at`.]** A notification whose transaction started before the newest
  listed one, but committed after the list was read, could be marked by "read up to" without being shown.
  → The worker processes one event at a time (`prefetch_count=1`) with one replica, so `delivered_at` follows
  commit order. If the worker is ever scaled out, revisit this. The notification would still be in the history,
  only not counted as unread.
- **[A rollback loses the read state.]** The rollback drops the column. Applying the migration again marks every
  delivered notification read.
  → No notification is lost, only unread markers. The previous release does not need the rollback (see Migration
  Plan), so it should only be run if the column itself is the problem.
- **[`read_at` of old history is the migration time.]** → `docs/notification.md` says so. Web shows only read or
  unread.
- **[Polling load.]** → One index scan per call, under the statement timeout. Web chooses the interval in #162.
- **[No requirement names the read state.]** #164 traces it to FR-NOT-02 and FR-NOT-06.
  → If the team wants its own ID, that is an edit to `requirements.md` for human approval. It does not change this
  design.

## Migration Plan

1. Merge with the migration. Compose runs `007_read_state.sql` as the migration user before the new image starts.
   It adds the column, the check, the index and the grant, and marks the delivered history read, in one
   transaction.
2. Deploy notification before web's #162. If web deploys first, the new paths answer `404` from the old
   notification. The `x-implemented` flags tell the web owner when the operations exist.
3. To roll back the code, redeploy the previous image. It works with the column in place, so the read state
   survives a code rollback.
4. Only if the schema itself must go: after the previous image is running, run `007_read_state.rollback.sql`:

   ```sql
   REVOKE UPDATE (read_at) ON notifications FROM notification_app;
   DROP INDEX notifications_account_unread_idx;
   ALTER TABLE notifications DROP COLUMN read_at;  -- drops the check with it
   ```

## Open Questions

- How often web polls the count, and whether it marks read on opening the list or on scrolling. This is #162's
  call and changes nothing here.
