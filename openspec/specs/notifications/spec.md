# notifications Specification

## Purpose
Keeps the notifications delivered to each passenger and lets the passenger read them in the web app, as their
notification history. Under ADR-007 a notification is delivered when notification stores it for the account.

## Requirements

### Requirement: List own notifications

Notification SHALL let an authenticated passenger list their own notifications, newest first by delivery
time, in pages linked by an opaque cursor. A page SHALL hold at most `limit` notifications (1 to 100, default
20), and following the cursors SHALL return every notification once. Notification SHALL reject a malformed
`limit` or `cursor`.

Implements: FR-NOT-06, NFR-SEC-08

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

### Requirement: Read one notification and its delivery status

Notification SHALL let an authenticated passenger read one of their notifications by id, with the time it was
delivered. Notification SHALL answer a notification id of another account exactly like an id that does not
exist.

Implements: FR-NOT-06, NFR-SEC-01, NFR-SEC-08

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

### Requirement: Notification content

Each notification SHALL carry its event type of interest, the type and version of the core event that caused
it, when the change occurred, when it was delivered, and the snapshot of the changed line, stop, trip, schedule
or disruption as core published it. The snapshot SHALL match the core data schema of that event type and
version. A notification SHALL carry no user-facing text of its own.

Implements: FR-NOT-06, FR-HIS-01

#### Scenario: Trip delay notification

- **GIVEN** a notification delivered for a `core.trip.delayed` event
- **WHEN** the passenger reads it
- **THEN** it has `event_type` `delay`, `change_type` `core.trip.delayed`, the event's `event_version` and
  `occurred_at`, its `delivered_at`, and a `snapshot` that is the trip as the event carried it.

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

Notification SHALL keep each notification unchanged for as long as the account exists, and SHALL store at most
one notification per account and core event. Both rules SHALL be enforced by the database.

Implements: FR-HIS-01, FR-NOT-03, NFR-DAT-01

#### Scenario: A later change does not overwrite an earlier notification

- **GIVEN** a passenger with a notification for a trip delay
- **WHEN** a later notification for the same trip is delivered, for example its cancellation
- **THEN** the passenger has both notifications, and the earlier one is unchanged.

#### Scenario: The application cannot rewrite history

- **WHEN** notification's application database role tries to update a stored notification
- **THEN** the database refuses the update and the notification is unchanged.

#### Scenario: Duplicate notification for the same event

- **GIVEN** a notification stored for an account and a core event
- **WHEN** a second notification for the same account and the same core event is stored, for example because
  the event was delivered twice
- **THEN** the database rejects it and the account still has one notification for that event.

### Requirement: Notification times are UTC instants

Notification SHALL store `occurred_at` and `delivered_at` as UTC instants, return them in UTC with a `Z`
suffix, and order notifications by instant, never by local time.

Implements: NFR-DAT-03

#### Scenario: Notifications on the night clocks go back

- **GIVEN** two notifications delivered at 01:30 Europe/Lisbon summer time and at 01:30 winter time on
  2026-10-25 (00:30Z and 01:30Z)
- **WHEN** the passenger lists their notifications
- **THEN** the one delivered at 01:30Z comes first, and both times are returned with a `Z` suffix.

#### Scenario: Trip that runs past midnight

- **GIVEN** a notification for a trip of service day 2026-10-24 with a stop at local time `24:35`
  (2026-10-24T23:35:00Z)
- **WHEN** the passenger reads it
- **THEN** the snapshot still holds service day `2026-10-24`, `local_time` `24:35` and `scheduled_at`
  `2026-10-24T23:35:00Z`, as core published them.

### Requirement: Passenger authentication and role for notifications

On both notification endpoints, notification SHALL verify the access token and its role itself, before it
validates the request or touches its database, SHALL accept only role `passenger`, and SHALL use the `sub`
claim as the account.

Implements: NFR-SEC-01, FR-NOT-06

#### Scenario: Missing or invalid token

- **WHEN** a request to a notification endpoint has no bearer token, or a token that is expired, signed with
  another key or otherwise invalid
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`
- **AND** reads no data.

#### Scenario: Staff token

- **WHEN** a valid token with role `staff` is sent to a notification endpoint
- **THEN** notification answers `403` with code `FORBIDDEN`.

### Requirement: Notification history when the database is unavailable

When its database cannot be reached or does not answer within its timeout, notification SHALL answer both
notification endpoints with `503` and code `DEPENDENCY_UNAVAILABLE`, without affecting any other component.

Implements: NFR-COM-05

#### Scenario: Database down

- **WHEN** the notification database is unreachable and a passenger with a valid token lists their
  notifications
- **THEN** notification answers `503` with code `DEPENDENCY_UNAVAILABLE` and the request's correlation id.

### Requirement: Notification history contract

Both notification endpoints SHALL be described in `contracts/openapi/notification-v1.yaml`, with their
parameters, responses, error codes, security requirement and examples, and every response that notification
returns SHALL validate against the schema declared for it.

Implements: NFR-COM-03

#### Scenario: Responses match the contract

- **WHEN** contract tests call both notification endpoints, including error cases
- **THEN** every response body validates against the response schema declared for that operation and status.

#### Scenario: Example snapshots match core's schemas

- **WHEN** contract tests read the notification examples in `notification-v1.yaml`
- **THEN** each example's `snapshot` validates against the core data schema of its `change_type`.
