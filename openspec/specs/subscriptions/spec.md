# subscriptions Specification

## Purpose
Lets passengers choose which lines, stops and trips they want to hear about, and which types of events
interest them. Notification uses these subscriptions and preferences to decide who receives a notification.

## Requirements

### Requirement: Subscribe to a line, a stop or a trip

Notification SHALL let an authenticated passenger subscribe to one line, stop or trip, identified by its target
type (`line`, `stop` or `trip`) and the target's core id, and SHALL store at most one subscription per passenger
and target, enforced by the database. A new subscription is active. Notification SHALL reject a malformed
request before storing anything, and SHALL limit each passenger to 100 subscriptions.

Implements: FR-SUB-01, NFR-SEC-08, NFR-DAT-01

#### Scenario: Passenger subscribes to a line

- **WHEN** a passenger sends `POST /api/v1/subscriptions` with `target_type` `line` and the id of a line
- **THEN** notification answers `201` with the new subscription, its `subscription_id`, the target and
  `active` true
- **AND** the subscription appears in that passenger's list.

#### Scenario: Passenger subscribes to a stop and to a trip

- **WHEN** a passenger subscribes to a stop and then to a scheduled trip
- **THEN** both subscriptions are stored with their own target type and id.

#### Scenario: Repeated subscription to the same target

- **GIVEN** a passenger already subscribed to a line
- **WHEN** the same passenger subscribes to that line again, for example because a timed-out request is
  retried
- **THEN** notification answers `409` with code `SUBSCRIPTION_ALREADY_EXISTS`
- **AND** the passenger still has exactly one subscription to that line.

#### Scenario: Concurrent subscriptions to the same target

- **WHEN** two requests of the same passenger subscribe to the same stop at the same time
- **THEN** exactly one subscription is stored
- **AND** the other request answers `409` with code `SUBSCRIPTION_ALREADY_EXISTS`.

#### Scenario: Two passengers subscribe to the same target

- **WHEN** two different passengers subscribe to the same trip
- **THEN** each passenger has their own subscription to that trip.

#### Scenario: Malformed subscription request

- **WHEN** a passenger sends a target type other than `line`, `stop` or `trip`, a target id that is not a UUID,
  a missing field or an unknown field
- **THEN** notification answers `400` with code `VALIDATION_ERROR`
- **AND** nothing is stored.

#### Scenario: Subscription limit reached

- **GIVEN** a passenger with 100 subscriptions
- **WHEN** the passenger subscribes to another target
- **THEN** notification answers `422` with code `SUBSCRIPTION_LIMIT_REACHED`
- **AND** the passenger still has 100 subscriptions.

#### Scenario: Target id is not checked against core

- **WHEN** a passenger subscribes with a well-formed id that notification has never seen in any event
- **THEN** notification stores the subscription without calling core.

### Requirement: List, pause, resume and remove own subscriptions

Notification SHALL let an authenticated passenger list their own subscriptions, newest first, pause or resume
one by setting `active`, and remove one. A passenger SHALL never see, change or remove another passenger's
subscription: notification SHALL answer a subscription id of another account exactly like an id that does
not exist. A removed subscription SHALL be deleted, not kept as history.

Implements: FR-SUB-02, NFR-SEC-01, NFR-DAT-01

#### Scenario: Passenger lists their subscriptions

- **GIVEN** two passengers with subscriptions of their own
- **WHEN** one of them sends `GET /api/v1/subscriptions`
- **THEN** the answer contains only that passenger's subscriptions, newest first.

#### Scenario: Passenger pauses and resumes a subscription

- **WHEN** a passenger sends `PATCH /api/v1/subscriptions/{subscription_id}` with `active` false
- **THEN** notification answers `200` with the subscription and `active` false, and its `updated_at` is later
  than before
- **AND** sending `active` true afterwards makes it active again.

#### Scenario: Passenger removes a subscription

- **WHEN** a passenger sends `DELETE /api/v1/subscriptions/{subscription_id}` for one of their subscriptions
- **THEN** notification answers `204`
- **AND** the subscription no longer appears in the list or in notification's database.

#### Scenario: Repeated removal

- **GIVEN** a subscription that the passenger has already removed
- **WHEN** the removal is sent again
- **THEN** notification answers `404` with code `SUBSCRIPTION_NOT_FOUND` and changes nothing.

#### Scenario: Another passenger's subscription

- **WHEN** a passenger sends `PATCH` or `DELETE` with the id of a subscription that belongs to another passenger
- **THEN** notification answers `404` with code `SUBSCRIPTION_NOT_FOUND`
- **AND** the other passenger's subscription is unchanged.

#### Scenario: Malformed update

- **WHEN** a passenger sends a subscription id that is not a UUID, or a `PATCH` body without a boolean `active`
  or with any other field
- **THEN** notification answers `400` with code `VALIDATION_ERROR` and changes nothing.

### Requirement: Notification preferences

Notification SHALL let an authenticated passenger read and replace their notification preferences: the set of
event types of interest, each one of `delay`, `cancellation`, `diversion` and `schedule_change`. A passenger who
never set preferences SHALL get all four types. An empty set SHALL be accepted and means that the passenger
wants no notifications. Preferences SHALL belong to one account only.

Implements: FR-SUB-03, NFR-SEC-08

#### Scenario: Passenger without stored preferences

- **WHEN** a passenger who never set preferences sends `GET /api/v1/notification-preferences`
- **THEN** notification answers `200` with all four event types.

#### Scenario: Passenger replaces preferences

- **WHEN** a passenger sends `PUT /api/v1/notification-preferences` with `event_types` `delay` and
  `cancellation`
- **THEN** notification answers `200` with exactly these two types
- **AND** a later `GET` returns the same two types.

#### Scenario: Repeated replacement

- **WHEN** the same `PUT` is sent twice, for example because a timed-out request is retried
- **THEN** both answers are `200` with the same preferences, and the passenger has one set of preferences.

#### Scenario: Passenger wants no notifications

- **WHEN** a passenger sends `PUT /api/v1/notification-preferences` with an empty `event_types` list
- **THEN** notification answers `200` with an empty list, and a later `GET` returns an empty list.

#### Scenario: Malformed preferences

- **WHEN** a passenger sends an unknown event type, the same type twice, a missing `event_types` or an unknown
  field
- **THEN** notification answers `400` with code `VALIDATION_ERROR`
- **AND** the stored preferences are unchanged.

#### Scenario: Preferences of different passengers are independent

- **WHEN** one passenger replaces their preferences
- **THEN** another passenger's preferences are unchanged.

### Requirement: Passenger authentication and role

On every subscription and preference endpoint, notification SHALL verify the access token and its role itself,
before it validates the request or touches its database, and SHALL accept only role `passenger`. It SHALL
verify tokens with its configured public key (ADR-005), never by calling core, and SHALL use the `sub` claim as
the account.

Implements: NFR-SEC-01, FR-SUB-01, FR-SUB-02, FR-SUB-03

#### Scenario: Missing token

- **WHEN** a request to any subscription or preference endpoint has no bearer token
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`
- **AND** reads and changes no data.

#### Scenario: Invalid token

- **WHEN** the token is expired, is signed with another key, uses an algorithm other than RS256 (including
  `none` and HS256), has an issuer other than `core` or an audience other than `metroisjustabus`, or lacks a
  required claim
- **THEN** notification answers `401` with code `AUTHENTICATION_REQUIRED`
- **AND** the answer and the log contain no part of the token.

#### Scenario: Staff token

- **WHEN** a valid token with role `staff` is sent to a subscription or preference endpoint
- **THEN** notification answers `403` with code `FORBIDDEN`.

#### Scenario: Token accepted without core

- **WHEN** core is not running and a passenger sends a valid token
- **THEN** notification verifies the token with its configured public key and serves the request.

### Requirement: Notification database unavailable

When its database cannot be reached or does not answer within its timeout, notification SHALL answer the
subscription and preference endpoints with `503` and code `DEPENDENCY_UNAVAILABLE`, without affecting any other
component.

Implements: NFR-COM-05

#### Scenario: Database down

- **WHEN** the notification database is unreachable and a passenger with a valid token lists their
  subscriptions
- **THEN** notification answers `503` with code `DEPENDENCY_UNAVAILABLE` and the request's correlation id
- **AND** the connection attempt is bounded by a connect timeout and every statement by a statement timeout.

### Requirement: Subscription and preference contract

The subscription and preference endpoints SHALL be described in `contracts/openapi/notification-v1.yaml`, with
their request bodies, responses, error codes, security requirement and examples, and every response that
notification returns SHALL validate against the schema declared for it.

Implements: NFR-COM-03

#### Scenario: Responses match the contract

- **WHEN** contract tests call every subscription and preference endpoint, including error cases
- **THEN** every response body validates against the response schema declared for that operation and status.

#### Scenario: Implemented and documented operations agree

- **WHEN** contract tests compare notification's routes with the operations in `notification-v1.yaml`
- **THEN** every implemented operation is documented and every documented operation is implemented.

### Requirement: Passenger web control to subscribe to a line, a stop or a trip

The web application SHALL show a signed-in passenger, on the screen of a line, a stop or a trip, whether they have a subscription to it, and SHALL let them create, pause, resume and remove that subscription through Notification's subscription operations, sending the passenger's token. The screens label these actions "Follow", "Pause", "Resume" and "Stop following".
Implements: FR-SUB-01, FR-SUB-02, NFR-SEC-01, NFR-COM-05, NFR-COM-06

#### Scenario: Subscribe to an item

- **WHEN** a signed-in passenger chooses "Follow" on a line, stop or trip without a subscription
- **THEN** the client sends `POST /api/v1/subscriptions` with the passenger's token and only `target_type` and `target_id`, and the control shows the subscription

#### Scenario: Pause, resume and stop following

- **WHEN** the passenger pauses, resumes or stops following an item they follow
- **THEN** the client sends `PATCH /api/v1/subscriptions/{subscription_id}` with `active` false or true, or `DELETE`, and the control shows the new state

#### Scenario: Repeated or concurrent subscribe

- **WHEN** Notification answers the subscribe with `409 SUBSCRIPTION_ALREADY_EXISTS`
- **THEN** the subscriptions are read again and the item shows as followed, without an error

#### Scenario: Subscription limit

- **WHEN** Notification answers `422 SUBSCRIPTION_LIMIT_REACHED`
- **THEN** the control says at most 100 lines, stops and trips can be followed

#### Scenario: Notification unavailable

- **WHEN** reading the subscriptions, or subscribing, pausing, resuming or removing, fails with `503`, a timeout or a gateway error
- **THEN** the control shows a translated message with the `correlation_id` and a retry action that repeats the read or the action, and the rest of the screen keeps working

#### Scenario: Visitor or staff

- **WHEN** a visitor or a staff member opens a line, stop or trip
- **THEN** no follow control is shown and no subscription is read

#### Scenario: Session rejected on an action

- **WHEN** Notification answers the passenger's subscribe, pause, resume or remove with `401`
- **THEN** the session ends, and the line, stop or trip screen shows the "session expired" notice with a link to sign in

#### Scenario: Session rejected on the background read

- **WHEN** Notification answers the subscriptions read with `401`
- **THEN** the session is kept, and the control says Notification could not confirm the sign-in, with a retry action; core and ticketing screens keep working

### Requirement: Passenger web screen for own subscriptions

The web application SHALL list the signed-in passenger's subscriptions, newest first, each named from core's line, stop or trip with its state and any active or planned disruption affecting it, and SHALL let the passenger pause, resume and remove each one.
Implements: FR-SUB-02, NFR-SEC-01, NFR-AVL-01

#### Scenario: Passenger consults own subscriptions

- **WHEN** a signed-in passenger opens the subscriptions screen
- **THEN** each subscription shows its type, the line code and name, the stop name, or the trip's line, first stop time and service day, whether it is paused, a link to the item, and the disruption highlight when a disruption affects it

#### Scenario: Trip past midnight

- **WHEN** a followed trip's first stop time is past 24:00 of its service day
- **THEN** the time is shown as the next day's time with the service day, as on the trip screen

#### Scenario: Trip cancelled

- **WHEN** a followed trip is cancelled
- **THEN** it is named as usual with its "Cancelled" status

#### Scenario: Trip withdrawn or run

- **WHEN** a followed trip is withdrawn, or its last stop's expected time has passed
- **THEN** it reads "No longer in service"

#### Scenario: Pause, resume or remove from the list

- **WHEN** the passenger pauses, resumes or removes a subscription in the list
- **THEN** the list shows the change, and a subscription removed elsewhere (`404 SUBSCRIPTION_NOT_FOUND`) makes the list reload

#### Scenario: Core unavailable or item no longer in service

- **WHEN** core does not answer, or no longer lists the followed line, stop or trip
- **THEN** the subscription is still listed with its type and can be paused or removed, and its name reads as unavailable or no longer in service

#### Scenario: Action fails

- **WHEN** pausing, resuming or removing a subscription in the list fails with `503`, a timeout or a gateway error
- **THEN** the subscription shows a translated message with the `correlation_id` and a retry action that repeats it

#### Scenario: No subscriptions

- **WHEN** the passenger has no subscriptions
- **THEN** the screen says so and explains that lines, stops and trips are followed from their own screens

#### Scenario: Visitor or staff

- **WHEN** a visitor or a staff member opens the subscriptions screen
- **THEN** nothing is read from Notification: the visitor is asked to sign in, and staff are told that subscriptions need a passenger account

### Requirement: Passenger web screen for notification preferences

The web application SHALL show the signed-in passenger's notification preferences as the four event types of interest, each a labelled checkbox, and SHALL replace the whole set with `PUT /api/v1/notification-preferences` when the passenger saves.
Implements: FR-SUB-03, NFR-SEC-01, NFR-USA-04

#### Scenario: Save preferences

- **WHEN** the passenger changes the selected event types and saves
- **THEN** the client sends the selected set with the passenger's token, and the screen says the preferences were saved

#### Scenario: No event type selected

- **WHEN** no event type is selected
- **THEN** the screen says no notifications will be received, and saving sends an empty list

#### Scenario: Notification unavailable

- **WHEN** reading or saving the preferences fails with `503`, a timeout or a gateway error
- **THEN** the preferences section shows a translated message with the `correlation_id` and a retry action, and the subscriptions stay usable

#### Scenario: Change while saving

- **WHEN** a save is in progress
- **THEN** the checkboxes and the save button are disabled until Notification answers

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the subscriptions screen, Notification answers the preferences read with `401`, or answers the save with `401`
- **THEN** no preferences are read for the visitor or staff member; a `401` on the read is shown as Notification not confirming the sign-in, with a retry action; a `401` on the save ends the session with the "session expired" notice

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

### Requirement: Passenger web section for notification time windows

The web application SHALL show the signed-in passenger's notification time windows on the subscriptions screen, SHALL let the passenger add, change and remove windows, each with its days, a start and an end, and SHALL replace the whole list with `PUT /api/v1/notification-preferences/time-windows` when the passenger saves.
Implements: FR-SUB-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-COM-06, NFR-AVL-03, NFR-DAT-03, NFR-USA-01, NFR-USA-03, NFR-USA-04

#### Scenario: Passenger without windows

- **WHEN** a passenger whose `GET` answers an empty `time_windows` list opens the subscriptions screen
- **THEN** the windows section says notifications arrive at any time

#### Scenario: Passenger adds and saves a window

- **WHEN** the passenger adds a window, ticks `Fri` then `Mon`, sets `07:00` to `09:30` and saves
- **THEN** the client sends `{"time_windows": [{"days": ["mon", "fri"], "start": "07:00", "end": "09:30"}]}` with the passenger's token, the section says the windows were saved, and the same window is shown when the screen is opened again

#### Scenario: Passenger changes and removes windows

- **WHEN** the passenger with two stored windows changes the end of the first and removes the second, then saves
- **THEN** the client sends a list with the changed first window only
- **AND** when the passenger then removes the last window and saves, the client sends an empty list and the section says notifications arrive at any time

#### Scenario: Window past midnight or for the whole day

- **WHEN** a window runs from `22:00` to `02:00`, or from `00:00` to `00:00`
- **THEN** the section says the first runs until 02:00 the next day and the second all day, and saving sends the times as typed

#### Scenario: Window on a clock-change day

- **WHEN** the passenger saves a window for `sun` from `07:00` to `09:30`, a Sunday on which Lisbon changes its clock
- **THEN** the client sends `07:00` and `09:30` unchanged, with no conversion to UTC, so Notification reads them on the Lisbon wall clock on both sides of the change

#### Scenario: Notification unavailable

- **WHEN** reading or saving the windows fails with `503`, a timeout or a gateway error
- **THEN** the section shows a translated message with the `correlation_id` and a retry action, a repeated save sends the same body, and the subscriptions and event types stay usable

#### Scenario: Change while saving

- **WHEN** a save is in progress
- **THEN** the windows, the add button and the save button are disabled until Notification answers

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the subscriptions screen, or Notification answers the windows read or the save with `401`
- **THEN** no windows are read for the visitor or staff member; a `401` on the read is shown as Notification not confirming the sign-in, with a retry action; a `401` on the save ends the session with the "session expired" notice

### Requirement: Time windows checked before sending

The web application SHALL send only time window lists the contract accepts, and SHALL keep the passenger's input when Notification refuses a list.
Implements: FR-SUB-04, NFR-SEC-08

#### Scenario: A window breaks a rule

- **WHEN** the passenger saves a window without days, or with an empty start or end
- **THEN** the section names the problem and sends nothing
- **AND** at 10 windows, adding another window is not offered and the section says 10 is the most

#### Scenario: Notification refuses the list

- **WHEN** the save answers `400` with code `VALIDATION_ERROR`
- **THEN** the section shows a translated sentence with Notification's message, keeps every window the passenger typed, and offers no retry
