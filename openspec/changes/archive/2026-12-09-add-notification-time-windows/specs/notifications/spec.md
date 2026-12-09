## ADDED Requirements

### Requirement: Hold a notification until the passenger's time window

When a matched passenger has time windows, notification SHALL store the notification in the event's transaction
with `delivered_at` at the moment of delivery if that moment is inside a window, and otherwise at the next moment a
window opens on the `Europe/Lisbon` wall clock. A change of windows SHALL apply to later deliveries only.

Implements: FR-SUB-04, NFR-DAT-03, FR-NOT-02, FR-NOT-03

#### Scenario: Inside a window

- **GIVEN** Ana is subscribed to line 3 and has one window for `mon` to `fri` from `07:00` to `09:30`
- **WHEN** a change on line 3 is delivered on Tuesday at 08:00 Lisbon time
- **THEN** Ana's notification has `delivered_at` at that moment and is in her history at once.

#### Scenario: Before a window

- **GIVEN** the same Ana
- **WHEN** a change on line 3 is delivered on Tuesday at 06:30 Lisbon time
- **THEN** Ana's notification is stored with `delivered_at` on Tuesday at 07:00.

#### Scenario: After the last window of the week

- **GIVEN** the same Ana
- **WHEN** a change on line 3 is delivered on Friday at 10:00 Lisbon time
- **THEN** Ana's notification has `delivered_at` on Monday at 07:00.

#### Scenario: Window past midnight

- **GIVEN** Rui is subscribed to line 3 and has one window for `fri` from `22:00` to `02:00`
- **WHEN** changes on line 3 are delivered on Saturday at 01:00 and on Saturday at 03:00 Lisbon time
- **THEN** the first notification has `delivered_at` at its moment of delivery
- **AND** the second has `delivered_at` on the next Friday at 22:00.

#### Scenario: Spring daylight-saving change

- **GIVEN** Rui has one window for `sun` from `01:30` to `03:00`
- **WHEN** a change is delivered on 2026-03-29 at 00:45 Lisbon time, before the clocks jump from 01:00 to 02:00
- **THEN** the notification has `delivered_at` at `2026-03-29T01:00:00Z`, the moment of the jump.

#### Scenario: Autumn daylight-saving change

- **GIVEN** Rui has one window for `sun` from `01:15` to `01:45`
- **WHEN** a change is delivered on 2026-10-25 at `00:50:00Z`, which is 01:50 Lisbon time the first time that hour
  happens
- **THEN** the notification has `delivered_at` at `2026-10-25T01:15:00Z`, 01:15 Lisbon time the second time.

#### Scenario: Passenger without windows

- **GIVEN** Rui is subscribed to line 3 and has no windows
- **WHEN** a change on line 3 is delivered at any time
- **THEN** Rui's notification has `delivered_at` at that moment.

#### Scenario: Event redelivered while a notification is held

- **GIVEN** Ana's notification for a change is held until 07:00
- **WHEN** the broker delivers the same event again at 06:40
- **THEN** Ana still has exactly one notification for the change, with `delivered_at` at 07:00.

#### Scenario: Windows changed while a notification is held

- **GIVEN** Ana's notification for a change is held until 07:00
- **WHEN** Ana removes her windows at 06:40
- **THEN** that notification keeps `delivered_at` at 07:00, and her next notification is delivered at once.

#### Scenario: Database fails while a held notification is stored

- **WHEN** the database fails after the matched passengers were read and before the commit
- **THEN** no notification of the change is stored, the event stays in the queue, and the retried event stores
  each held notification once.

## MODIFIED Requirements

### Requirement: List own notifications

Notification SHALL let an authenticated passenger list their own delivered notifications, newest first by
delivery time, in pages linked by an opaque cursor. A page SHALL hold at most `limit` notifications (1 to 100,
default 20), and following the cursors SHALL return every notification once. Notification SHALL reject a malformed
`limit` or `cursor`. A notification held until the passenger's time window SHALL appear only from its
`delivered_at`.

Implements: FR-NOT-06, FR-SUB-04, NFR-SEC-08

#### Scenario: Passenger lists their notifications

- **GIVEN** two passengers with notifications of their own
- **WHEN** one of them sends `GET /api/v1/notifications`
- **THEN** notification answers `200` with only that passenger's notifications in `items`, newest
  `delivered_at` first
- **AND** `next_cursor` is null when no notifications are left.

#### Scenario: Passenger pages through their history

- **GIVEN** a passenger with 45 notifications
- **WHEN** the passenger sends `GET /api/v1/notifications?limit=20` and then follows each `next_cursor`
- **THEN** the pages hold 20, 20 and 5 notifications, newest first, and every notification appears exactly
  once.

#### Scenario: Notification delivered while the passenger pages

- **GIVEN** a passenger who has read the first page of their notifications
- **WHEN** a new notification is delivered to that passenger and the passenger follows `next_cursor`
- **THEN** the remaining pages hold exactly the notifications that were older than the first page, each once
- **AND** the new notification appears at the top of a new first page.

#### Scenario: Passenger without notifications

- **WHEN** a passenger who has no notifications sends `GET /api/v1/notifications`
- **THEN** notification answers `200` with an empty `items` and a null `next_cursor`.

#### Scenario: Malformed paging parameters

- **WHEN** a passenger sends a `limit` that is not an integer from 1 to 100, or a `cursor` that notification
  did not issue
- **THEN** notification answers `400` with code `VALIDATION_ERROR`.

#### Scenario: Held notification appears when it is delivered

- **GIVEN** a passenger with a notification held until 07:00 Lisbon time
- **WHEN** the passenger lists their notifications at 06:50 and again at 07:00
- **THEN** the first list does not contain it
- **AND** the second list has it at the top, with `delivered_at` at 07:00.

### Requirement: Read one notification and its delivery status

Notification SHALL let an authenticated passenger read one of their notifications by id, with the time it was
delivered. Notification SHALL answer a notification id of another account, or of a notification not yet delivered,
exactly like an id that does not exist.

Implements: FR-NOT-06, FR-SUB-04, NFR-SEC-01, NFR-SEC-08

#### Scenario: Passenger reads a notification

- **WHEN** a passenger sends `GET /api/v1/notifications/{notification_id}` for one of their notifications
- **THEN** notification answers `200` with that notification, including `delivered_at`.

#### Scenario: Another passenger's notification

- **WHEN** a passenger sends `GET /api/v1/notifications/{notification_id}` with the id of another passenger's
  notification
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`, exactly as for an id that does not
  exist.

#### Scenario: Malformed notification id

- **WHEN** a passenger sends a notification id that is not a UUID
- **THEN** notification answers `400` with code `VALIDATION_ERROR`.

#### Scenario: Notification not yet delivered

- **GIVEN** a passenger with a notification held until 07:00 Lisbon time
- **WHEN** the passenger reads it by id at 06:50, and again at 07:00
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND` the first time
- **AND** `200` with the notification the second time.

### Requirement: Delivery status, retries and timeliness

Notification SHALL record when each notification was delivered. A failed delivery SHALL be retried with the
change, after 1, 2, 4 and 8 s with 2 s per attempt; after the last attempt the change SHALL stay queued and be
delivered after recovery. Under nominal conditions a change SHALL be
delivered within 60 s to every passenger whose time windows do not hold it.

Implements: FR-NOT-04, FR-NOT-05, NFR-PRF-03, NFR-DAT-03, FR-SUB-04

#### Scenario: Delivery status recorded

- **WHEN** a change that occurred at `2026-10-25T01:30:00Z`, during the hour that repeats in Lisbon when the
  clocks go back, is delivered to a passenger
- **THEN** the notification keeps that `occurred_at` as the same UTC instant, records `delivered_at` in UTC, and
  the history API returns both with `Z`.

#### Scenario: Notification database unavailable

- **GIVEN** Rui is subscribed to line 3 and the notification database cannot be reached
- **WHEN** core publishes a change on line 3
- **THEN** the worker retries after 1, 2, 4 and 8 s, puts the event back in the queue and exits
- **AND** after the database and the worker are back, Rui gets exactly one notification for the change.

#### Scenario: Worker restarts in the middle of the queue

- **GIVEN** five changes on line 3 in the queue and a worker that stops after it has delivered two of them
- **WHEN** the worker starts again
- **THEN** Rui has exactly five notifications, one per change.

#### Scenario: Delivered within 60 s

- **GIVEN** the system runs under nominal conditions
- **WHEN** core publishes a change that matches a passenger without time windows
- **THEN** `delivered_at` is less than 60 s after the event's `occurred_at`, both compared as UTC instants.

### Requirement: Delete an account's notification data with the account

When notification consumes `core.account.deleted`, it SHALL delete that account's subscriptions,
notification preferences, time windows and notifications in the same transaction as the event's processed record.
It SHALL keep no record of the account id, and its logs SHALL NOT contain the account id.

Implements: FR-ACC-05, NFR-DAT-01, NFR-SEC-06

#### Scenario: Account deleted

- **GIVEN** two passengers, each with subscriptions, preferences, time windows and notifications
- **WHEN** `core.account.deleted` arrives for one of them
- **THEN** that passenger's subscriptions, preferences, time windows and notifications are deleted
- **AND** the other passenger's data is unchanged
- **AND** no log line contains the deleted account id.

#### Scenario: Account deletion delivered twice

- **WHEN** the same `core.account.deleted` event is delivered again
- **THEN** nothing more is deleted and the event is acknowledged.

#### Scenario: Database fails during the deletion

- **WHEN** the database fails after some of the account's rows were deleted and before the commit
- **THEN** none of the account's rows are deleted
- **AND** the event stays in the queue and is retried.

### Requirement: Delivery logs without personal data

The worker SHALL log each accepted change with the number of notifications it delivered, the number of them held
for a time window when there is any, and the event's `correlation_id`, and SHALL NOT log account ids.

Implements: NFR-OBS-01, NFR-SEC-06

#### Scenario: Accepted change logged

- **WHEN** a change is delivered to two passengers
- **THEN** the worker logs one JSON line with outcome `accepted`, the count `2` and the event's
  `correlation_id`, and no account id appears in the logs.

#### Scenario: Accepted change with a held notification logged

- **WHEN** a change reaches three passengers and one of them is outside their time windows
- **THEN** the worker logs one JSON line `accepted, 3 notifications, 1 held` with the event's `correlation_id`,
  and no account id appears in the logs.
