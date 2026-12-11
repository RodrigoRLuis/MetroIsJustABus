# notifications Specification

## Purpose
Keeps the notifications delivered to each passenger and lets the passenger read them in the web app, as their
notification history. Under ADR-007 a notification is delivered when notification stores it for the account.

## Requirements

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

### Requirement: Notification content

Each notification SHALL carry its event type of interest, the type and version of the core event that caused
it, when the change occurred, when it was delivered, when the passenger read it (null while unread), and the
snapshot of the changed line, stop, trip, schedule or disruption as core published it. The snapshot SHALL match
the core data schema of that event type and version. A notification SHALL carry no user-facing text of its own.

Implements: FR-NOT-06, FR-HIS-01

#### Scenario: Trip delay notification

- **GIVEN** a notification delivered for a `core.trip.delayed` event
- **WHEN** the passenger reads it
- **THEN** it has `event_type` `delay`, `change_type` `core.trip.delayed`, the event's `event_version` and
  `occurred_at`, its `delivered_at`, its `read_at`, and a `snapshot` that is the trip as the event carried it.

#### Scenario: Disruption notification

- **GIVEN** a notification delivered for a `core.disruption.registered` event of type `diversion`
- **WHEN** the passenger reads it
- **THEN** its `snapshot` is the disruption as the event carried it, including the staff's passenger-facing
  `description`.

#### Scenario: Notifications from two versions of a core event

- **GIVEN** a notification stored from a `core.trip.delayed` event of version 1
- **WHEN** a notification from version 2 of the same event type is stored for the same passenger
- **THEN** each keeps its own `event_version` and its snapshot as core published it.

#### Scenario: A notification without a valid event version

- **WHEN** a notification is stored without an `event_version`, or with a version below 1
- **THEN** the database rejects it.

### Requirement: Notification history is retained

Notification SHALL keep the content of each notification unchanged for as long as the account exists, and SHALL
store at most one notification per account and core event. The only field of a stored notification that SHALL
change is `read_at`, which SHALL never be earlier than `delivered_at`. These rules SHALL be enforced by the
database.

Implements: FR-HIS-01, FR-NOT-03, NFR-DAT-01

#### Scenario: A later change does not overwrite an earlier notification

- **GIVEN** a passenger with a notification for a trip delay
- **WHEN** a later notification for the same trip is delivered, for example its cancellation
- **THEN** the passenger has both notifications, and the earlier one is unchanged.

#### Scenario: The application cannot rewrite history

- **WHEN** notification's application database role tries to update any field of a stored notification other
  than `read_at`
- **THEN** the database refuses the update and the notification is unchanged.

#### Scenario: The application can record that a notification was read

- **WHEN** notification's application database role sets `read_at` of a delivered notification to an instant at
  or after its `delivered_at`
- **THEN** the database accepts the update and every other field of the notification is unchanged.

#### Scenario: A read time before delivery

- **WHEN** a notification's `read_at` is set to an instant before its `delivered_at`
- **THEN** the database rejects the update.

#### Scenario: Duplicate notification for the same event

- **GIVEN** a notification stored for an account and a core event
- **WHEN** a second notification for the same account and the same core event is stored, for example because
  the event was delivered twice
- **THEN** the database rejects it and the account still has one notification for that event.

### Requirement: Notification times are UTC instants

Notification SHALL store `occurred_at`, `delivered_at` and `read_at` as UTC instants, return them in UTC with a
`Z` suffix, and order and compare notifications by instant, never by local time.

Implements: NFR-DAT-03

#### Scenario: Notifications on the night clocks go back

- **GIVEN** two notifications delivered at 01:30 Europe/Lisbon summer time and at 01:30 winter time on
  2026-10-25 (00:30Z and 01:30Z)
- **WHEN** the passenger lists their notifications
- **THEN** the one delivered at 01:30Z comes first, and both times are returned with a `Z` suffix.

#### Scenario: Read time returned in UTC

- **GIVEN** a notification that the passenger marked read at 01:30 Europe/Lisbon winter time on 2026-10-25
- **WHEN** the passenger reads it
- **THEN** its `read_at` is `2026-10-25T01:30:00Z`, or that instant with fractional seconds, with a `Z` suffix.

#### Scenario: Trip that runs past midnight

- **GIVEN** a notification for a trip of service day 2026-10-24 with a stop at local time `24:35`
  (2026-10-24T23:35:00Z)
- **WHEN** the passenger reads it
- **THEN** the snapshot still holds service day `2026-10-24`, `local_time` `24:35` and `scheduled_at`
  `2026-10-24T23:35:00Z`, as core published them.

### Requirement: Passenger authentication and role for notifications

On every notification history endpoint (list, read one, mark one read, mark read up to an instant, and unread
count), notification SHALL verify the access token and its role itself, before it validates the request or
touches its database, SHALL accept only role `passenger`, and SHALL use the `sub` claim as the account.

Implements: NFR-SEC-01, FR-NOT-06

#### Scenario: Missing or invalid token

- **WHEN** a request to a notification endpoint has no bearer token, or a token that is expired, signed with
  another key or otherwise invalid
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`
- **AND** reads and changes no data.

#### Scenario: Staff token

- **WHEN** a valid token with role `staff` is sent to a notification endpoint
- **THEN** notification answers `403` with code `FORBIDDEN`
- **AND** marks nothing read.

#### Scenario: Malformed request without a token

- **WHEN** a request to `POST /api/v1/notifications/read` has no bearer token and a malformed body
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`, not `400`.

### Requirement: Notification history when the database is unavailable

When its database cannot be reached or does not answer within its timeout, notification SHALL answer every
notification history endpoint with `503` and code `DEPENDENCY_UNAVAILABLE`, without affecting any other
component. A mark that fails this way SHALL leave every notification as it was.

Implements: NFR-COM-05

#### Scenario: Database down

- **WHEN** the notification database is unreachable and a passenger with a valid token lists their
  notifications
- **THEN** notification answers `503` with code `DEPENDENCY_UNAVAILABLE` and the request's correlation id.

#### Scenario: Database down while marking read or counting

- **WHEN** the notification database is unreachable or exceeds its timeout and a passenger marks a notification
  read, reads up to an instant or reads the unread count
- **THEN** notification answers `503` with code `DEPENDENCY_UNAVAILABLE` and the request's correlation id
- **AND** once the database is back, the passenger's notifications are as unread as before.

### Requirement: Notification history contract

Every notification history endpoint SHALL be described in `contracts/openapi/notification-v1.yaml`, with its
parameters, request body, responses, error codes, security requirement and examples, and every response that
notification returns SHALL validate against the schema declared for it. Adding the read state SHALL only add
operations and fields, so a client built for the previous version keeps working.

Implements: NFR-COM-03, NFR-COM-08

#### Scenario: Responses match the contract

- **WHEN** contract tests call every notification history endpoint, including error cases
- **THEN** every response body validates against the response schema declared for that operation and status.

#### Scenario: Example snapshots match core's schemas

- **WHEN** contract tests read the notification examples in `notification-v1.yaml`
- **THEN** each example's `snapshot` validates against the core data schema of its `change_type`.

#### Scenario: Clients of the previous version

- **WHEN** a client built for the previous version lists or reads notifications
- **THEN** every field it used is still returned with the same name, type and meaning
- **AND** every request it sent is still accepted.

### Requirement: Consume core events without losing them

Notification SHALL consume the core events that core routes to its queue `notification.core-events.v1` and
SHALL acknowledge an event only after its outcome is committed in the notification database. An event that is
published while notification is stopped, restarting, or unable to reach its database or the broker SHALL stay
in the queue and SHALL be processed once notification recovers. Retries SHALL be bounded.

Implements: FR-NOT-05, NFR-COM-02, NFR-COM-05, NFR-AVL-04

#### Scenario: Events published while notification is stopped

- **GIVEN** the notification worker is stopped
- **WHEN** core publishes three events routed to notification
- **THEN** the events wait in the durable queue
- **AND** when the worker starts, it processes all three and the queue is empty.

#### Scenario: Worker restarts in the middle of the queue

- **GIVEN** five events in the queue and a worker that stops after it has processed two of them
- **WHEN** the worker starts again
- **THEN** it processes the remaining three, and each of the five events is processed once.

#### Scenario: Database unavailable

- **GIVEN** the notification database cannot be reached
- **WHEN** the worker receives an event
- **THEN** it retries the event after 1, 2, 4 and 8 s, each attempt limited to 2 s
- **AND** after the last failed attempt it returns the event to the queue unacknowledged and exits with a
  non-zero status, so that the container restarts
- **AND** the event is processed once the database is reachable again.

#### Scenario: Broker connection lost

- **GIVEN** a running worker
- **WHEN** its connection to the broker is lost
- **THEN** it reconnects, retrying after 1, 2, 4 and 8 s, and resumes consuming
- **AND** if the broker is still unreachable after the last attempt, the worker exits with a non-zero status.

### Requirement: Process each event at most once

Notification SHALL record the `event_id` of every event it processes in the same transaction as the event's
effect, and SHALL acknowledge a repeated event without applying it again.

Implements: NFR-COM-06

#### Scenario: Duplicate event

- **WHEN** the same event, with the same `event_id`, is delivered twice
- **THEN** its effect is applied once
- **AND** both deliveries are acknowledged.

#### Scenario: Connection lost after commit and before acknowledgement

- **GIVEN** the worker has committed an event's outcome
- **WHEN** its broker connection is lost before it acknowledges the event
- **THEN** the broker delivers the event again
- **AND** the worker acknowledges it without applying it a second time.

### Requirement: Ignore stale changes

For each line, stop, trip, schedule and disruption, notification SHALL keep the `occurred_at` of the newest
change it has consumed. An event whose `occurred_at` is earlier than that SHALL be recorded as processed and
acknowledged, and SHALL have no other effect. Notification SHALL compare these instants in UTC, and SHALL treat
an event with the same `occurred_at` as the newest change as not stale.

Implements: NFR-REL-06, NFR-DAT-03

#### Scenario: Older change arrives after a newer one

- **GIVEN** notification has consumed `core.trip.cancelled` for a trip, with `occurred_at` 10:05Z
- **WHEN** `core.trip.delayed` for the same trip arrives with `occurred_at` 10:00Z
- **THEN** notification records the delayed event as stale
- **AND** the newest change for that trip stays at 10:05Z.

#### Scenario: Changes during the night the clocks go back

- **GIVEN** notification has consumed a change to a trip that runs past midnight (service day 2026-10-24, stop
  times up to `24:35`), with `occurred_at` `2026-10-25T01:30:00+01:00`, which is 00:30Z
- **WHEN** a change to the same trip arrives with `occurred_at` `2026-10-25T01:10:00+00:00`, which is 01:10Z
- **THEN** notification treats the second change as the newer one, although its local clock time is earlier.

#### Scenario: Older change to another resource

- **GIVEN** notification has consumed a change to a trip
- **WHEN** an older change arrives for another trip or for the trip's line
- **THEN** that change is not stale.

### Requirement: Reject malformed events without blocking the queue

Notification SHALL validate every message against its contract in `contracts/events/`: the envelope, an event
type routed to notification, an `event_version` it handles for that type, and that version's data schema,
ignoring fields the contract does not define. A message that fails SHALL be rejected without requeue and
logged at error level with the reason and its `event_id` if it has one, and the events after it SHALL still be
processed.

Implements: NFR-COM-03, NFR-SEC-08, NFR-COM-08

#### Scenario: Malformed message between valid events

- **GIVEN** the queue holds a valid event, then a message that is not JSON, then another valid event
- **WHEN** the worker consumes them
- **THEN** both valid events are processed
- **AND** the malformed message is removed from the queue and an error log line states the reason.

#### Scenario: Message that does not follow its contract

- **WHEN** a message names an unknown event type or one not routed to notification (`core.trip.scheduled`),
  has an `event_version` that notification does not handle for its type, has an `event_id` that is not a
  UUID or an `occurred_at` that is not a date-time, or has data without a required field
- **THEN** the worker rejects it without requeue and processes the next event.

#### Scenario: A later version of an event contract exists

- **GIVEN** `contracts/events/` holds `core.trip.updated-v2.schema.json` next to its v1
- **WHEN** a `core.trip.updated` event with `event_version` 1 arrives, and then one with `event_version` 2
- **THEN** the worker processes the v1 event
- **AND** it rejects the v2 event without requeue, with the reason `event_version: const 1`.

#### Scenario: Fields the contract does not define

- **WHEN** a valid event carries an envelope field or a data field that its contract does not define
- **THEN** notification processes the event and ignores the field.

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

### Requirement: Keep notification failures away from other functions

The notification API SHALL NOT depend on the broker or on the worker, and a stopped or failing worker SHALL NOT
affect core's publishing or any other component. The worker SHALL report itself healthy to the container
orchestration only while it is consuming, and SHALL log every event outcome as a JSON line with the event's
`correlation_id`, event type and `event_id`.

Implements: NFR-AVL-01, NFR-OBS-01, NFR-OBS-03, NFR-OBS-04

#### Scenario: Worker stopped

- **GIVEN** the notification worker is stopped
- **WHEN** core publishes an event and a passenger reads their notification history
- **THEN** core's publish succeeds and the event waits in the queue
- **AND** the notification API answers the passenger as usual.

#### Scenario: Broker down

- **WHEN** the broker is down while the notification API starts or runs
- **THEN** the notification API starts and answers, because it neither uses nor waits for the broker.

#### Scenario: Worker cannot make progress

- **WHEN** the worker has not consumed or waited on its queue for 15 s, for example while it retries an
  unreachable database
- **THEN** its healthcheck reports it unhealthy.

#### Scenario: Event outcome logged

- **WHEN** the worker processes, skips or rejects an event
- **THEN** it writes one JSON log line with the outcome, the event type, the `event_id` and the event's
  `correlation_id`.

### Requirement: Accept version 2 of network events

Notification SHALL accept `event_version` 1 and 2 of the `core.stop.*` and `core.line.*` events routed to it,
validate each against the contract of its own type and version, and process a valid one like any other event.
It SHALL reject any other version of these types without requeue.

Implements: FR-NET-06, NFR-COM-03, NFR-COM-06, NFR-COM-08, NFR-SEC-08, NFR-TST-04

#### Scenario: Version 2 line change from core

- **WHEN** core publishes a `core.line.updated` event with `event_version` 2 and `line-v2` data
- **THEN** the worker processes it and records its `event_id`
- **AND** the newest known change of that line moves to the event's `occurred_at`.

#### Scenario: Version 1 network event

- **WHEN** a `core.stop.updated` event with `event_version` 1 and `stop-v1` data arrives
- **THEN** the worker processes it.

#### Scenario: Version 2 event that breaks its contract

- **WHEN** a `core.line.updated` event with `event_version` 2 has a stop without `travel_minutes`, or a
  `core.stop.updated` event with `event_version` 2 has no number in `latitude`
- **THEN** the worker rejects it without requeue, with a reason that names the field and the rule but not the
  value
- **AND** it processes the next event.

#### Scenario: Version notification does not handle

- **WHEN** a `core.stop.updated` event has `event_version` 3
- **THEN** the worker rejects it without requeue, with the reason `event_version: enum [1, 2]`.

#### Scenario: Version 2 event delivered twice

- **WHEN** the same `core.stop.updated` event with `event_version` 2 is delivered twice
- **THEN** its effect is applied once and the second delivery is recorded as a duplicate.

### Requirement: Serve version 2 line and stop snapshots in the history

The notification history SHALL return a line or stop notification with the `event_version` of the core event
that caused it, and with a snapshot that follows that version's data schema: `line-v1` or `stop-v1` for
version 1, `line-v2` or `stop-v2` for version 2.

Implements: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01

#### Scenario: Version 2 line notification

- **GIVEN** a notification stored for the passenger from a `core.line.updated` event with `event_version` 2
- **WHEN** the passenger reads it
- **THEN** it has `event_version` 2, its snapshot holds each stop's `travel_minutes`, and the response follows
  `notification-v1.yaml`.

#### Scenario: Another passenger's version 2 notification

- **GIVEN** a notification from a `core.stop.updated` event with `event_version` 2, stored for another
  passenger
- **WHEN** the passenger asks for it by id
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`.

### Requirement: Passenger web screen for the notification history

The web application SHALL show the signed-in passenger's notifications, newest first, in pages of 20 linked by `next_cursor`, each as a translated sentence chosen by its `change_type`, and for `core.trip.reinstated` also by its `event_type`, with details from its snapshot, when the change occurred and when it was delivered, in `Europe/Lisbon` time.
Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-DAT-03, NFR-USA-04

#### Scenario: Passenger consults the history

- **WHEN** a signed-in passenger opens the notifications screen
- **THEN** the client calls `GET /api/v1/notifications?limit=20` with the passenger's token and shows each notification's sentence, details, occurrence time and delivery time

#### Scenario: Notification details from the snapshot

- **WHEN** a notification is about a trip, a disruption, a schedule, a line or a stop
- **THEN** it shows the trip's line code, first stop time and service day with a link to the trip; the disruption's type, description and window; the schedule's name and validity; the line's code and name; or the stop's name

#### Scenario: Trip past midnight

- **WHEN** a trip notification's first stop time is past 24:00 of its service day
- **THEN** the time is shown as the next day's time with the service day, as on the trip screen

#### Scenario: Times across a daylight-saving change

- **WHEN** a notification happened or was delivered on the day Lisbon changes its clocks
- **THEN** its times are shown in the Lisbon time that applied at that instant

#### Scenario: Reinstated trip that stays cancelled

- **WHEN** a notification has `change_type` `core.trip.reinstated` and `event_type` `cancellation`
- **THEN** its sentence says the trip is back in the schedule but stays cancelled

#### Scenario: Reinstated trip that runs again

- **WHEN** a notification has `change_type` `core.trip.reinstated` and `event_type` `schedule_change`
- **THEN** its sentence says the trip runs again

#### Scenario: Unknown change type

- **WHEN** a notification has a `change_type` the web application does not know
- **THEN** it is shown with its event type, the generic sentence "Something you follow changed", its times and no details

#### Scenario: Incomplete or invalid snapshot

- **WHEN** a notification has a known `change_type` but its snapshot lacks the expected fields or has a time that is not a valid date
- **THEN** it is shown with its own sentence and its times, without the details that cannot be read, and the screen keeps working

#### Scenario: Older notifications

- **WHEN** the passenger asks for older notifications and the last page had a `next_cursor`
- **THEN** the client reads the next page with that cursor and appends it, and the action disappears when `next_cursor` is null

#### Scenario: Empty history

- **WHEN** the passenger has no notifications
- **THEN** the screen says there are no notifications yet

#### Scenario: Notification unavailable

- **WHEN** reading a page fails with `503`, a timeout or a gateway error
- **THEN** the screen shows a translated message with the `correlation_id` and a retry action, keeps the notifications already shown, and the rest of the app keeps working

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the notifications screen, or Notification answers a page read with `401`
- **THEN** nothing is read for the visitor or staff member, who are asked to sign in or told it needs a passenger account; a `401` is shown as Notification not confirming the sign-in, with a retry action, and the session is kept

### Requirement: Retry a failed event a bounded number of times

When the worker cannot process a valid event for a reason other than an unreachable database, it SHALL acknowledge the event only after putting it in notification's retry queue with a delay of 1, 2, 4 or 8 s for the first to fourth retry. When the fourth retry also fails, it SHALL reject the event without requeue so that it reaches `notification.core-events.v1.dlq`. In both cases it SHALL keep consuming the events after it.

Implements: NFR-COM-05, NFR-COM-06, NFR-AVL-04

#### Scenario: Event fails once and then succeeds

- **GIVEN** an event whose processing fails on the first attempt only
- **WHEN** the worker receives it
- **THEN** the event returns to `notification.core-events.v1` after 1 s and is processed
- **AND** its effect is applied once.

#### Scenario: Event keeps failing

- **GIVEN** an event whose processing always fails
- **WHEN** the worker receives it
- **THEN** it retries the event after 1, 2, 4 and 8 s
- **AND** after the fifth failed attempt the event is in `notification.core-events.v1.dlq`, and the worker logs
  at error level the event type, `event_id`, `correlation_id`, the number of attempts and the error type
- **AND** `ticketing.core-events.v1` and its dead-letter queue are unaffected.

#### Scenario: A failing event does not block the queue

- **GIVEN** an event whose processing always fails, followed by a valid event in the queue
- **WHEN** the worker consumes the queue
- **THEN** it processes the second event while the first waits in the retry queue
- **AND** the worker does not exit.

#### Scenario: Database outage does not spend the retry budget

- **GIVEN** the notification database is unreachable
- **WHEN** the worker receives an event
- **THEN** the event is not put in the retry queue: it is returned to the queue unacknowledged and the worker
  exits with a non-zero status
- **AND** once the database is reachable the event still has its four retries.

#### Scenario: Retry cannot be scheduled

- **GIVEN** an event whose processing fails
- **WHEN** the broker does not confirm the event's copy in the retry queue
- **THEN** the worker returns the event to the queue unacknowledged and handles it as a lost broker connection.

#### Scenario: Worker stops after scheduling a retry and before acknowledging

- **GIVEN** the worker put a failed event in the retry queue
- **WHEN** it stops before acknowledging the original delivery
- **THEN** the event is delivered again from both queues
- **AND** its effect is applied at most once.

### Requirement: Accept version 2 of schedule events

Notification SHALL accept `event_version` 1 and 2 of the `core.schedule.published` and `core.schedule.withdrawn`
events, validate each against the contract of its own type and version, and process a valid one like any other
event. It SHALL reject any other version of these types without requeue.

Implements: FR-NET-06, NFR-COM-03, NFR-COM-06, NFR-COM-08, NFR-SEC-08, NFR-TST-04

#### Scenario: Version 2 schedule publication from core

- **WHEN** core publishes a `core.schedule.published` event with `event_version` 2 and `schedule-summary-v2` data
- **THEN** the worker processes it and records its `event_id`
- **AND** the newest known change of that schedule moves to the event's `occurred_at`.

#### Scenario: Version 1 schedule event

- **WHEN** a `core.schedule.withdrawn` event with `event_version` 1 and `schedule-summary-v1` data arrives
- **THEN** the worker processes it.

#### Scenario: Version 2 schedule event that breaks its contract

- **WHEN** a `core.schedule.published` event with `event_version` 2 has data without `line_id`
- **THEN** the worker rejects it without requeue, with the reason `data: required line_id`
- **AND** it processes the next event.

#### Scenario: Schedule event version notification does not handle

- **WHEN** a `core.schedule.withdrawn` event has `event_version` 3
- **THEN** the worker rejects it without requeue, with the reason `event_version: enum [1, 2]`.

#### Scenario: Version 2 schedule event delivered twice

- **WHEN** the same `core.schedule.published` event with `event_version` 2 is delivered twice
- **THEN** its effect is applied once and the second delivery is recorded as a duplicate.

### Requirement: Serve version 2 schedule snapshots in the history

The notification history SHALL return a schedule notification with the `event_version` of the core event that
caused it, and with a snapshot that follows that version's data schema: `schedule-summary-v1` for version 1,
`schedule-summary-v2` for version 2.

Implements: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01

#### Scenario: Version 2 schedule notification

- **GIVEN** a notification stored for the passenger from a `core.schedule.published` event with `event_version` 2
- **WHEN** the passenger reads it
- **THEN** it has `event_version` 2, its snapshot has no `outdated`, and the response follows
  `notification-v1.yaml`.

#### Scenario: Another passenger's version 2 schedule notification

- **GIVEN** a notification from a `core.schedule.withdrawn` event with `event_version` 2, stored for another
  passenger
- **WHEN** the passenger asks for it by id
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`.

### Requirement: Match a change to its subscribers, including indirect matches

When notification accepts a fresh core change, it SHALL determine the affected passengers from the lines, stops
and trips that the event's data names, without calling core: a trip with its line and stops, a disruption's
expanded scope, a schedule's line, a line with its stops, or a stop. Only active subscriptions SHALL match.

Implements: FR-NOT-01, NFR-COM-06

#### Scenario: Direct match on a trip

- **GIVEN** Ana is subscribed to trip T
- **WHEN** core publishes `core.trip.delayed` for trip T
- **THEN** Ana gets a notification for that event.

#### Scenario: Indirect match through the trip's line and stops

- **GIVEN** Rui is subscribed to line 3 and Eva to stop Santos, and neither to trip T
- **WHEN** core publishes `core.trip.cancelled` for trip T of line 3, which serves Santos
- **THEN** Rui and Eva each get a notification for that event.

#### Scenario: Diversion reaches the alternative stop

- **GIVEN** Eva is subscribed to stop Sodré
- **WHEN** core publishes `core.trip.diverted` for a trip whose stop Santos is not served, with Sodré as its
  alternative stop
- **THEN** Eva gets a notification for that event.

#### Scenario: Disruption reaches its expanded scope

- **GIVEN** passengers subscribed to a line, a stop and a trip that a disruption's `line_ids`, `stop_ids` and
  `trip_ids` list
- **WHEN** core publishes `core.disruption.registered` for that disruption
- **THEN** each of them gets one notification for that event.

#### Scenario: Schedule, line and stop changes

- **WHEN** core publishes `core.schedule.published` for line 3, `core.line.deactivated` for line 3, or
  `core.stop.updated` for stop Santos
- **THEN** the schedule change reaches the subscribers of line 3, the line change reaches the subscribers of
  line 3 and of every stop in its sequence, and the stop change reaches the subscribers of Santos.

#### Scenario: Trip event caused by a disruption

- **GIVEN** a disruption whose expanded scope includes trip T
- **WHEN** core publishes `core.trip.cancelled` for trip T with that disruption as `cause_disruption_id`
- **THEN** the trip event delivers no notification, and the subscribers of trip T, its line and its stops are
  notified once, by the disruption's own event.

#### Scenario: No match

- **GIVEN** Ana is subscribed only to line 7, and Rui's subscription to line 3 is paused
- **WHEN** core publishes `core.trip.delayed` for a trip of line 3
- **THEN** neither Ana nor Rui gets a notification, and the event is still recorded as processed.

#### Scenario: Stale or duplicate change

- **WHEN** the worker receives an event it has already processed, or a change older than the newest one it has
  for the same resource
- **THEN** it delivers no notification for it.

### Requirement: Apply each passenger's preferences

Notification SHALL deliver a change only to passengers whose preferences include the change's event type of
interest: `delay`, `cancellation`, `diversion` or `schedule_change`, mapped from the core event type, from a
disruption's type, and from the status of a trip reinstated without a cause. A capacity change
(`core.trip.updated`) SHALL notify nobody. A passenger with no stored preferences SHALL get all four.

Implements: FR-SUB-03, FR-NOT-01

#### Scenario: Preferences filter the change

- **GIVEN** Ana and Rui are subscribed to line 3, Ana wants only `delay`, and Rui has no stored preferences
- **WHEN** core publishes `core.trip.cancelled` for a trip of line 3
- **THEN** Rui gets a notification with event type `cancellation`, and Ana gets none.

#### Scenario: Disruption type decides the event type

- **GIVEN** Ana is subscribed to line 3 and wants only `diversion`
- **WHEN** core publishes `core.disruption.registered` for a disruption of type `diversion` on line 3
- **THEN** Ana gets a notification with event type `diversion`.

#### Scenario: Reinstated trip by its status

- **GIVEN** Ana is subscribed to trip T and wants only `cancellation`, and Rui is subscribed to trip T and wants
  only `schedule_change`
- **WHEN** core publishes `core.trip.reinstated` for trip T without a cause and with `status` `cancelled`, and
  later one with `status` `scheduled`
- **THEN** Ana gets a notification with event type `cancellation` for the first, and Rui gets one with event type
  `schedule_change` for the second.

#### Scenario: Capacity change

- **GIVEN** Ana is subscribed to trip T and has no stored preferences
- **WHEN** core publishes `core.trip.updated` for trip T
- **THEN** Ana gets no notification, and the event is still recorded as processed.

#### Scenario: No event types wanted

- **GIVEN** Ana is subscribed to line 3 and stored an empty list of event types
- **WHEN** any change on line 3 is consumed
- **THEN** Ana gets no notification.

### Requirement: Deliver in-app at most once per change

Notification SHALL deliver a change by storing one notification per matched passenger, holding the event's
data unchanged, in the transaction that records the event as processed. A passenger SHALL get at most one
notification per change, through any number of matching subscriptions and any number of deliveries.

Implements: FR-NOT-02, FR-NOT-03, NFR-REL-01, NFR-COM-06

#### Scenario: Several matching subscriptions

- **GIVEN** Ana is subscribed to line 3, to stop Santos and to trip T
- **WHEN** core publishes `core.trip.delayed` for trip T of line 3, which serves Santos
- **THEN** Ana gets exactly one notification for that event.

#### Scenario: Event redelivered after the commit

- **GIVEN** the worker committed a change's notifications and lost the broker connection before acknowledging it
- **WHEN** the broker delivers the same event again
- **THEN** no passenger gets a second notification for it.

#### Scenario: Passenger reads the delivered change

- **GIVEN** Rui is subscribed to line 3
- **WHEN** core publishes `core.trip.cancelled` for a trip of line 3 through its publisher and the broker
- **THEN** `GET /api/v1/notifications` with Rui's token lists it with `event_type` `cancellation`,
  `change_type` `core.trip.cancelled` and the trip as its snapshot, and another passenger's list does not.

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

### Requirement: Read state of a notification

Each notification SHALL have a read state: `read_at`, the instant the passenger marked it read, or null while it
is unread. A notification SHALL be unread when it is stored, and SHALL become read only when its passenger marks
it read. Once set, `read_at` SHALL NOT change through the API. Notifications already delivered when the read state
is introduced SHALL start read; notifications still held for a time window at that moment SHALL start unread.

Implements: FR-NOT-02, FR-NOT-06, NFR-DAT-01

#### Scenario: A new notification is unread

- **WHEN** a notification is delivered to a passenger
- **THEN** the passenger reads it with `read_at` null
- **AND** it counts in the passenger's unread count.

#### Scenario: Each passenger has their own read state

- **GIVEN** two passengers subscribed to the same line, each with a notification for the same change
- **WHEN** one of them marks their notification read
- **THEN** that passenger's notification has a `read_at`
- **AND** the other passenger's notification is still unread.

#### Scenario: History delivered before the read state was introduced

- **GIVEN** a passenger with three notifications delivered before the release that introduces the read state,
  and one notification held until a later time window
- **WHEN** that release's migration runs
- **THEN** the three delivered notifications are read and the passenger's unread count is 0
- **AND** the held notification is unread, and counts as unread once it is delivered.

#### Scenario: Read state deleted with the account

- **GIVEN** a passenger with read and unread notifications
- **WHEN** `core.account.deleted` arrives for that passenger
- **THEN** the notifications are deleted together with their read state.

### Requirement: Mark one notification read

Notification SHALL let an authenticated passenger mark one of their delivered notifications read with
`POST /api/v1/notifications/{notification_id}/read`, and SHALL answer `200` with the notification. Marking it
again SHALL keep its first `read_at`. An id of another account or of a notification not yet delivered SHALL
answer like an unknown id and change nothing.

Implements: FR-NOT-06, NFR-SEC-01, NFR-SEC-08, NFR-COM-06

#### Scenario: Passenger marks a notification read

- **GIVEN** a passenger with an unread notification
- **WHEN** the passenger sends `POST /api/v1/notifications/{notification_id}/read` for it
- **THEN** notification answers `200` with the notification, whose `read_at` is set
- **AND** the passenger's unread count is one lower.

#### Scenario: Notification marked read twice

- **GIVEN** a passenger who marked a notification read at 08:00
- **WHEN** the passenger sends the same request again at 08:05, for example because the first answer was lost
- **THEN** notification answers `200` with the notification, whose `read_at` is still the 08:00 instant
- **AND** the unread count does not change.

#### Scenario: Another passenger's notification

- **WHEN** a passenger sends `POST /api/v1/notifications/{notification_id}/read` with the id of another
  passenger's notification
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`, exactly as for an id that does not
  exist
- **AND** the other passenger's notification is still unread.

#### Scenario: Notification not yet delivered

- **GIVEN** a passenger with a notification held until 07:00 Lisbon time
- **WHEN** the passenger marks it read by id at 06:50
- **THEN** notification answers `404` with code `NOTIFICATION_NOT_FOUND`
- **AND** the notification is unread when it is delivered at 07:00.

#### Scenario: Malformed notification id

- **WHEN** a passenger sends `POST /api/v1/notifications/{notification_id}/read` with an id that is not a UUID
- **THEN** notification answers `400` with code `VALIDATION_ERROR`.

### Requirement: Mark notifications read up to an instant

With `POST /api/v1/notifications/read` and `{"up_to": "<UTC instant>"}`, notification SHALL mark read each of
the passenger's unread delivered notifications with `delivered_at` at or before `up_to`, and none after it. A
future `up_to` SHALL count as the present. Notification SHALL answer `200` with `{"unread": n}`, the count left,
SHALL keep every existing `read_at`, and SHALL reject any other body.

Implements: FR-NOT-06, NFR-SEC-01, NFR-SEC-08, NFR-COM-06, NFR-DAT-03

#### Scenario: Read up to the newest notification

- **GIVEN** a passenger with five unread notifications
- **WHEN** the passenger sends `POST /api/v1/notifications/read` with `up_to` equal to the `delivered_at` of the
  newest one
- **THEN** notification answers `200` with `{"unread": 0}`
- **AND** all five notifications have a `read_at`.

#### Scenario: Notifications delivered after up_to stay unread

- **GIVEN** a passenger with notifications delivered at 08:00, 08:10 and 08:20
- **WHEN** the passenger reads up to the 08:10 instant
- **THEN** the 08:00 and 08:10 notifications are read
- **AND** the 08:20 notification is unread and notification answers `{"unread": 1}`.

#### Scenario: Other passengers' notifications are untouched

- **GIVEN** two passengers with unread notifications delivered at the same instants
- **WHEN** one of them reads up to the newest instant
- **THEN** only that passenger's notifications are read
- **AND** the other passenger's unread count does not change.

#### Scenario: up_to in the future

- **GIVEN** a passenger with an unread notification delivered at 06:40 and a notification held until 07:00 Lisbon
  time
- **WHEN** the passenger sends, at 06:50, an `up_to` of 09:00 the same day
- **THEN** the 06:40 notification is read and notification answers `{"unread": 0}`
- **AND** at 07:00 the held notification is delivered unread and the unread count is 1.

#### Scenario: Read up to an instant on the night clocks go back

- **GIVEN** a passenger with unread notifications delivered at 01:30 Europe/Lisbon summer time and at 01:30 winter
  time on 2026-10-25 (00:30Z and 01:30Z)
- **WHEN** the passenger reads up to `2026-10-25T00:30:00Z`
- **THEN** only the notification delivered at 00:30Z is read
- **AND** notification answers `{"unread": 1}`.

#### Scenario: Repeated and concurrent requests

- **GIVEN** a passenger with unread notifications
- **WHEN** the same `POST /api/v1/notifications/read` is sent twice at the same time, and again later
- **THEN** every request answers `200` with the same `{"unread": n}`
- **AND** each notification's `read_at` is set once and is not changed by the later requests.

#### Scenario: Malformed request

- **WHEN** a passenger sends a body without `up_to`, with an `up_to` that is not a UTC instant ending in `Z`
  (such as the local time `2026-10-25T01:30:00` or `2026-10-25T01:30:00+01:00`), with any other field, or that is
  not a JSON object
- **THEN** notification answers `400` with code `VALIDATION_ERROR`
- **AND** marks nothing read.

### Requirement: Unread notification count

Notification SHALL answer `GET /api/v1/notifications/unread-count` from an authenticated passenger with `200` and
`{"unread": n}`, where `n` is the number of that passenger's delivered notifications that are unread. A
notification held for a time window SHALL count only from its `delivered_at`. The count SHALL respond within the
consultation target of NFR-PRF-01 for a passenger with a long history, so that web can poll it.

Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-PRF-01

#### Scenario: Passenger reads their unread count

- **GIVEN** a passenger with three unread and two read notifications, and another passenger with unread
  notifications
- **WHEN** the passenger sends `GET /api/v1/notifications/unread-count`
- **THEN** notification answers `200` with `{"unread": 3}`.

#### Scenario: Passenger without notifications

- **WHEN** a passenger who has no notifications sends `GET /api/v1/notifications/unread-count`
- **THEN** notification answers `200` with `{"unread": 0}`.

#### Scenario: Held notification counts once it is delivered

- **GIVEN** a passenger without unread notifications and a notification held until 07:00 Lisbon time
- **WHEN** the passenger reads the count at 06:50 and again at 07:00
- **THEN** the first answer is `{"unread": 0}`
- **AND** the second is `{"unread": 1}`.

#### Scenario: Count without a passenger token

- **WHEN** `GET /api/v1/notifications/unread-count` has no valid bearer token, or a valid token with role `staff`
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`, or `403` with code `FORBIDDEN`, as
  "Passenger authentication and role for notifications" requires
- **AND** counts nothing.

#### Scenario: Count for a long history

- **GIVEN** a passenger with 10,000 notifications, 50 of them unread
- **WHEN** the passenger reads the count
- **THEN** notification answers `{"unread": 50}` within 500 ms under nominal load.

### Requirement: Unread notification badge in the web application
The web application SHALL show signed-in passengers a notification bell linking to their notifications, with notification's unread count in a badge, "9+" above nine and hidden at zero, read on load, sign-in, tab focus and every 60 s while visible.
Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05, NFR-USA-03

#### Scenario: Passenger has unread notifications
- **WHEN** a signed-in passenger opens the app and `GET /api/v1/notifications/unread-count` answers `{unread: 3}`
- **THEN** the bell shows a badge "3" and is announced as "Notifications, 3 unread notifications"

#### Scenario: Many or none unread
- **WHEN** the count is 12, or 0
- **THEN** the badge shows "9+", or is not shown

#### Scenario: Count refreshed
- **WHEN** the tab regains focus, or 60 s pass while it is visible
- **THEN** the count is read again and the badge follows it

#### Scenario: Hidden tab
- **WHEN** the tab is hidden
- **THEN** the count is not read until it becomes visible again

#### Scenario: Notification unavailable
- **WHEN** the count read answers `503`, times out or fails on the network
- **THEN** the badge is hidden, the bell still opens the notifications screen, and nothing else on the screen changes

#### Scenario: Visitor or staff
- **WHEN** a visitor or a staff member uses the app
- **THEN** no bell is shown and the count is never read

#### Scenario: Session refused
- **WHEN** the count read answers `401`
- **THEN** the session ends and the session-expired notice is shown

### Requirement: Read state on the web notifications screen
The web application SHALL highlight unread notifications on the passenger's notifications screen and, after the first page loads, mark them read with `POST /api/v1/notifications/read` up to the newest `delivered_at` shown, setting the badge to the count it answers.
Implements: FR-NOT-06, NFR-COM-05, NFR-COM-06, NFR-USA-03

#### Scenario: Opening the screen marks notifications read
- **WHEN** a passenger opens the notifications screen and the first page's newest notification was delivered at `2026-12-07T07:45:02.118420Z`
- **THEN** the client sends `{up_to: "2026-12-07T07:45:02.118420Z"}` once, with a 1 s timeout, and the badge shows the `unread` it answers

#### Scenario: Unread notifications highlighted
- **WHEN** a notification on the page has `read_at` null
- **THEN** it is marked with an "Unread" tag and a highlighted edge, not by colour alone, for the rest of the visit

#### Scenario: Empty history
- **WHEN** the first page has no notifications
- **THEN** nothing is marked read

#### Scenario: Marking fails
- **WHEN** the mark-read call answers `503`, times out or fails on the network
- **THEN** the list stays shown without an error message, the badge keeps its count, and the call is not retried until the next visit or Refresh

#### Scenario: Session refused while marking
- **WHEN** the mark-read call answers `401`
- **THEN** the session ends and the session-expired notice is shown
