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
