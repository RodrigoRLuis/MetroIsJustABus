## ADDED Requirements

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

## MODIFIED Requirements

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
