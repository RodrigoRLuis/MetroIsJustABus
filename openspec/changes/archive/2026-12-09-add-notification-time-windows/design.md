# Design

## Context

- Preferences today:
  - `notification_preferences` holds one row per passenger who set event types. No row means all four types
    (#81).
  - `GET` and `PUT /api/v1/notification-preferences` read and replace the whole set.
  - The web's preferences screen sends only `event_types` (`web/src/api/notification.ts`).
- Delivery (#129, TD-004 of `add-notification-matching-and-delivery`):
  - One `INSERT ... SELECT` stores one notification per matched passenger, in the transaction that records the
    event as processed.
  - `delivered_at` comes from the column's default, the database's `now()`.
  - `UNIQUE (account_id, event_id)` keeps one notification per passenger and change.
- History (#84):
  - The list is ordered by `delivered_at` and then id, newest first, with an opaque cursor.
  - The app role has no `UPDATE` on `notifications`, so a notification never changes after it is stored
    (#84 TD-002).
- Time rules of the project context:
  - Instants are stored in UTC and shown in `Europe/Lisbon` only in the UI.
  - Tests inject time and never use real clocks.
  - Lisbon changes its clocks at 01:00 UTC:
    - on 2026-03-29, local 01:00 jumps to 02:00;
    - on 2026-10-25, local 02:00 goes back to 01:00, so the hour from 01:00 to 02:00 happens twice.
- The notification owner decided on 2026-12-09:
  - a change outside a passenger's windows is held until the next window, not dropped;
  - a window has days of the week, a start and an end.

## Goals / Non-Goals

Goals:

- Passengers read and replace their time windows through notification's API (FR-SUB-04).
- A matched passenger outside their windows gets the notification when the next window opens, and loses none
  (FR-NOT-02, FR-NOT-03).
- Windows behave correctly across daylight-saving changes and past midnight (NFR-DAT-03).
- The history shows a held notification only once it is delivered (FR-NOT-06).
- The windows are deleted with the account (FR-ACC-05, NFR-DAT-01).

Non-Goals:

- The web screen for the windows. It is a follow-up issue for the web owner.
- Windows per subscription. FR-SUB-04 and #46 place them in the passenger's preferences.
- Time zones other than `Europe/Lisbon`.
- Changing the delivery time of notifications already held when the windows change (TD-008).
- Merging a held notification with a later change that supersedes it.

## Decisions

### TD-001: The windows are a sub-resource of the preferences (FR-SUB-04, NFR-COM-03)

`GET /api/v1/notification-preferences/time-windows` reads the windows.
`PUT /api/v1/notification-preferences/time-windows` replaces the whole list with `{"time_windows": [...]}`.
Sending the same `PUT` again gives the same result. The event-type preferences and their endpoints do not change.

Alternatives rejected:

- **A `time_windows` field in `NotificationPreferences`.** The web's screen sends only `event_types`.
  - If an absent field meant "no windows", every save from that screen would erase the windows.
  - If it meant "keep the windows", `PUT` would no longer replace the whole resource, as #81 promised.

  Either way, `GET` would also return a field the web does not expect.
- **`PATCH` on the preferences.** It adds partial-update rules for one field and keeps the same coupling to the
  web's screen.

### TD-002: Shape and meaning of a window (FR-SUB-04, NFR-DAT-03)

A window is written as `{"days": ["mon", "tue"], "start": "07:00", "end": "09:30"}`:

- `days` lists one to seven days, each of `mon` to `sun` at most once;
- `start` and `end` match `^([01][0-9]|2[0-3]):[0-5][0-9]$`.

The days and times are read on the `Europe/Lisbon` wall clock. A moment is inside a window when its Lisbon wall
clock time is:

- for `start` before `end`: on a listed day, at or after `start` and before `end`;
- for `end` before `start`, a window past midnight: on a listed day at or after `start`, or on the day after a
  listed day before `end`;
- for `start` equal to `end`, a whole day: on a listed day at or after `start`, or on the day after a listed day
  before `start`, which is 24 hours of wall clock.

A passenger has at most 10 windows. Windows may overlap, and a moment inside any of them is inside. The list keeps
the order it was sent in. A passenger with no windows, because they never set any or stored an empty list, has no
restriction.

Alternatives rejected:

- **The same windows every day.** The notification owner chose days of the week.
- **Seconds.** They add nothing a passenger would set.
- **A time zone per passenger.** No requirement asks for one, and the project context shows times in Lisbon.
- **Rejecting `start` equal to `end`.** A whole day would then need `00:00` to `23:59`, which leaves out one
  minute.

### TD-003: Hold until the next window, decided at the moment of delivery (FR-SUB-04, FR-NOT-02, NFR-PRF-03)

The moment of delivery is when the worker handles the event, read from an injected clock. If that moment is inside
one of the passenger's windows, or the passenger has none, `delivered_at` is the moment of delivery, from the
database's `now()` as today. Otherwise `delivered_at` is the next moment that is inside a window (TD-004).

Either way, the notification is stored in the event's transaction. The unique key, the processed record and account
deletion work as before. The 60 s target of NFR-PRF-03 applies to delivery that no window holds. A held
notification is delivered later because the passenger chose so.

Alternatives rejected:

- **Drop the change.** The notification owner rejected this, because a passenger could miss a cancellation.
- **Store it at once with a "quiet" flag.** This changes the contract and the web, and it does not restrict
  anything: the notification would still appear in the history at once.
- **Decide by the event's `occurred_at`.** A change from inside a window that waits in the queue until the window
  closes, for example while the database is down, would appear outside the window. The moment of delivery
  respects the passenger's windows in every case. A redelivery changes nothing, because the first commit wins.

### TD-004: Next opening across daylight-saving changes (NFR-DAT-03)

TD-002's rule is applied to each moment's Lisbon wall clock, with Python's `zoneinfo`. The next opening is the
earliest moment after the moment of delivery that is inside a window. A moment's status can only change where
the wall clock reaches a window's start or where the clocks change, so the candidates are:

- each window's start on each of the next fifteen local days. A window that lies wholly in the skipped hour does
  not open that day, so its next opening can be two weeks away;
- when a start falls in the hour skipped on the spring change, the moment the clocks jump instead;
- when a start falls in the repeated autumn hour, both occurrences;
- every clock change in those fifteen days. When the clocks go back, a moment of the repeated hour can be inside a
  window again without passing its start, for example `00:30` to `01:30`.

The earliest candidate after the moment of delivery that is inside a window is the opening. A unit test compares
the result with a minute-by-minute scan, for every kind of window and for moments across both 2026 change days.

Alternatives rejected:

- **Compute in SQL.** `AT TIME ZONE` converts instants, but the gap and the repeated hour need the same candidate
  rules in SQL. That is harder to read and to test with an injected clock.
- **Scan minute by minute when delivering.** It can take up to 21,600 steps per passenger and event.

### TD-005: Storage (NFR-DAT-01, FR-ACC-05)

Migration `006_time_windows.sql` adds the table:

```sql
CREATE TABLE notification_time_windows (
    account_id UUID NOT NULL,
    position SMALLINT NOT NULL,            -- 0 to 9: the order the passenger sent
    days TEXT[] NOT NULL,                  -- one to seven distinct of mon..sun
    start_time TIME(0) NOT NULL,           -- whole minutes
    end_time TIME(0) NOT NULL,
    PRIMARY KEY (account_id, position)
);
```

- Checks guard the position range, the days and whole minutes.
- Only passengers with windows have rows.
- There is no foreign key to `notification_preferences`: a passenger may set windows without storing event types,
  and keeps all four types.
- Replacing the windows takes the passenger's advisory lock, the one subscriptions already use, then deletes and
  inserts in one transaction. Concurrent or repeated `PUT`s therefore leave exactly the last list.
- The rows live as long as the account. Account deletion removes them with the passenger's other data.
- The default privileges of `002_application_privileges.sql` give the app role access.
- The rollback drops the table.

Alternative rejected: **a JSONB column in `notification_preferences`.** Windows alone would then need a
preferences row, and JSON checked in SQL is weaker than typed columns with checks.

### TD-006: Delivery with a time for each passenger (FR-NOT-02, FR-NOT-03, NFR-REL-01)

In the event's transaction:

1. One `SELECT` returns the matched passengers with their windows. It uses the same conditions as today's
   statement: an active subscription to one of the event's targets, and preferences that include the event type.
2. The event service computes each passenger's delivery time with TD-003 and TD-004. The time is none for a
   passenger delivered at once.
3. One `INSERT ... SELECT FROM unnest(...)` stores the notifications with `GREATEST(time, now())`, under
   `ON CONFLICT (account_id, event_id) DO NOTHING`. `GREATEST` ignores a missing time. It also never stores a
   time before the database's `now()`, so a worker clock that is behind cannot put a notification under pages
   already read (TD-007). `RETURNING delivered_at <> now()` says which stored rows are held.

The result keeps the count of stored notifications and adds how many are held. The log line becomes
`accepted, 3 notifications, 1 held`. The `, 1 held` part appears only when some notification is held, and the log
line never includes account ids.

Alternatives rejected:

- **One statement that computes the opening in SQL.** See TD-004.
- **A job that releases held notifications.** It needs a scheduler and `UPDATE` on `notifications`. A stored
  future `delivered_at` and the history filter (TD-007) need neither.

### TD-007: The history shows only delivered notifications (FR-NOT-06, NFR-SEC-01)

- The list and the read by id add `delivered_at <= now()`.
- Reading a held notification by id answers `404 NOTIFICATION_NOT_FOUND`, as for an unknown id.
- The cursor does not change. A held notification becomes visible with a `delivered_at` newer than every page
  already read, so it shows at the top of a new first page, like any new delivery.
- The page after a cursor applies the filter too. Cursors are not signed, so a passenger can make one up with a
  later position, and without the filter it would show a held notification early.
- The existing index `(account_id, delivered_at DESC, id DESC)` serves the filter.

`now()` is the database's clock, the same clock that stamps notifications delivered at once. The worker's clock
decides only the opening of a held notification. Both hosts keep their clocks in sync, so a small difference only
moves visibility by that much.

### TD-008: A change of windows applies to later deliveries (FR-SUB-04)

Held notifications keep their `delivered_at`, because a notification never changes after it is stored (#84
TD-002). A passenger who removes their windows sees each held notification when its time comes. The windows hold a
notification for at most a week, or two around the spring change (TD-004), so the wait is bounded.

Alternative rejected: **re-timing held notifications on `PUT`.** It needs `UPDATE` on `notifications` and breaks
#84's rule.

### TD-009: Layering

- `notification/subscriptions/windows.py` holds:
  - the window value and its parsing from JSON;
  - `is_inside(windows, moment)` and `next_opening(windows, moment)`.

  It does no I/O and has no clock.
- The subscriptions API and service validate and store the windows. The event service asks the module for each
  passenger's delivery time, using its injected clock.
- The repositories hold SQL only.

## Cross-component interactions

- **Web to notification** for the windows endpoints:
  - Synchronous HTTP, because the passenger waits for the save (NFR-COM-04).
  - The contract is `contracts/openapi/notification-v1.yaml`.
  - Timeouts and retries are those of the other preference endpoints: a statement timeout on the server, and
    retries by the client.
  - If notification's database is down, the endpoints answer `503 DEPENDENCY_UNAVAILABLE` (NFR-COM-05).
  - A repeated `PUT` gives the same result (NFR-COM-06).
  - Everything happens in one component and one transaction.
- **Core to notification:** the events are unchanged. Delivery stays in the event's transaction, as in #129.

## Data

- `notification_time_windows` is owned by notification (TD-005). It is replaced by `PUT` and deleted with the
  account.
- `notifications.delivered_at` may now be in the future while a notification is held. Its meaning becomes "when
  the passenger can see it".
- Migration 006 only adds a table, so the previous release keeps working on the migrated database.

## Risks / Trade-offs

- **A held notification can be stale when it appears.** For example, a delay at 06:30 and its correction at 06:50
  both show at 07:00. A later change would be needed to merge them.
- **Until the web has a screen, passengers can set windows only through the API.** FR-SUB-04 is fully usable only
  after the web follow-up.
- **The log count includes held notifications.** The `, N held` part says how many.
- **Rollback.** After a rollback, held notifications show at once with a future `delivered_at`.
- **Clock difference between the worker and the database.** It moves visibility by seconds at most (TD-007).

## Migration Plan

1. Merge with the migration. Compose runs `006_time_windows.sql` before the new image starts.
2. Nothing needs backfilling. Passengers have no windows until they set them.
3. To roll back, redeploy the previous image, then run `006_time_windows.rollback.sql`.
