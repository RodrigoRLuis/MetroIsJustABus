## ADDED Requirements

### Requirement: Notification time windows

Notification SHALL let an authenticated passenger read and replace their list of notification time windows, at
most 10, which MAY overlap. A passenger who never set windows, or who stored an empty list, SHALL have no
restriction. Windows and event types SHALL be replaced independently, and windows SHALL belong to one account only.

Implements: FR-SUB-04, NFR-SEC-01, NFR-SEC-08

#### Scenario: Passenger without windows

- **WHEN** a passenger who never set windows sends `GET /api/v1/notification-preferences/time-windows`
- **THEN** notification answers `200` with an empty `time_windows` list.

#### Scenario: Passenger replaces windows

- **WHEN** a passenger sends `PUT /api/v1/notification-preferences/time-windows` with one window for `mon` to
  `fri` from `07:00` to `09:30` and one for `sat` from `22:00` to `02:00`
- **THEN** notification answers `200` with exactly these two windows, in the order sent
- **AND** a later `GET` returns the same two windows.

#### Scenario: Repeated replacement

- **WHEN** the same `PUT` is sent twice, for example because a timed-out request is retried
- **THEN** both answers are `200` with the same windows, and the passenger has one list of windows.

#### Scenario: Passenger removes their windows

- **WHEN** a passenger sends `PUT /api/v1/notification-preferences/time-windows` with an empty `time_windows` list
- **THEN** notification answers `200` with an empty list, and the passenger's later notifications are no longer
  held.

#### Scenario: Windows and event types are independent

- **GIVEN** a passenger who wants only `delay` and has one window
- **WHEN** the passenger replaces the windows, and later replaces the event types
- **THEN** the event types are still only `delay` after the first replacement, and the windows are unchanged after
  the second.

#### Scenario: Windows of different passengers are independent

- **WHEN** one passenger replaces their windows
- **THEN** another passenger's windows are unchanged.

#### Scenario: Missing token or staff token

- **WHEN** a request to either windows endpoint has no bearer token, or a valid token with role `staff`
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`, or `403` with code `FORBIDDEN` for the
  staff token
- **AND** reads and changes no windows.

#### Scenario: Database down

- **WHEN** the notification database is unreachable and a passenger with a valid token reads or replaces their
  windows
- **THEN** notification answers `503` with code `DEPENDENCY_UNAVAILABLE` and the request's correlation id.

### Requirement: Shape of a time window

Each window SHALL name one to seven distinct days of the week from `mon` to `sun`, and a `start` and an `end` in
`HH:MM` from `00:00` to `23:59`, read on the `Europe/Lisbon` wall clock. A window whose `end` is before its `start`
SHALL pass midnight and belong to the day it starts. A window whose `start` equals its `end` SHALL last 24 hours.

Implements: FR-SUB-04, NFR-DAT-03, NFR-SEC-08

#### Scenario: Window past midnight

- **WHEN** a passenger stores a window for `fri` from `22:00` to `02:00`
- **THEN** notification answers `200` with that window
- **AND** a moment on Saturday at 01:00 Lisbon time is inside it, and one on Friday at 01:00 is not.

#### Scenario: Whole-day window

- **WHEN** a passenger stores a window for `sat` and `sun` from `00:00` to `00:00`
- **THEN** every moment of Saturday and Sunday, Lisbon time, is inside it.

#### Scenario: Malformed windows

- **WHEN** a passenger sends a window with an unknown day, the same day twice, no days, a time that is not `HH:MM`
  from `00:00` to `23:59` (such as `7:00`, `24:00` or `07:00:00`), a missing or unknown field, more than 10
  windows, or a body without `time_windows`
- **THEN** notification answers `400` with code `VALIDATION_ERROR`
- **AND** the stored windows are unchanged.
