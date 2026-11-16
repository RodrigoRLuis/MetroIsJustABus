# Spec Delta

## Purpose

Lets a passenger choose which lines, stops and trips they want to hear about, and how: the
subscriptions and notification preferences that decide who is notified of a change.

## ADDED Requirements

### Requirement: Passenger creates a subscription

The notification service SHALL let an authenticated passenger subscribe to one line, one stop or
one trip, identified by its type and UUID, and SHALL store the subscription against the
passenger's own account.

Implements: FR-SUB-01, NFR-SEC-08

#### Scenario: Subscribe to a line

- **WHEN** a passenger sends `POST /api/v1/subscriptions` with `target_type` `line` and a valid `target_id`
- **THEN** the service responds 201 with the new subscription, including its `subscription_id`, target, `active` true and `created_at` in UTC
- **AND** the subscription belongs to the account in the token, whatever the request body says.

#### Scenario: Subscribe to a stop or a trip

- **WHEN** a passenger subscribes with `target_type` `stop` or `trip`
- **THEN** the service responds 201 in the same way as for a line.

#### Scenario: Duplicate subscription

- **WHEN** a passenger subscribes to a target they are already subscribed to, including a retried request
- **THEN** the service responds 409 with error code `SUBSCRIPTION_EXISTS`
- **AND** the passenger still has exactly one subscription to that target.

#### Scenario: Invalid input

- **WHEN** the body is not a JSON object, `target_type` is not `line`, `stop` or `trip`, or `target_id` is not a UUID
- **THEN** the service responds 400 with error code `VALIDATION_ERROR` and stores nothing.

### Requirement: Passenger lists, modifies and removes subscriptions

The notification service SHALL let a passenger list their subscriptions, change the target or the
`active` flag of one of them, and remove one of them.

Implements: FR-SUB-02

#### Scenario: List own subscriptions

- **WHEN** a passenger sends `GET /api/v1/subscriptions`
- **THEN** the service responds 200 with that passenger's subscriptions only, newest first.

#### Scenario: Pause a subscription

- **WHEN** a passenger sends `PATCH /api/v1/subscriptions/{subscription_id}` with `active` false
- **THEN** the service responds 200 with the updated subscription
- **AND** the subscription no longer produces notifications until it is set active again.

#### Scenario: Change the target

- **WHEN** a passenger patches a subscription with a new `target_type` and `target_id`
- **THEN** the service responds 200 with the updated subscription.

#### Scenario: Change collides with another subscription

- **WHEN** a passenger changes a subscription's target to one they are already subscribed to
- **THEN** the service responds 409 with error code `SUBSCRIPTION_EXISTS` and leaves both subscriptions unchanged.

#### Scenario: Remove a subscription

- **WHEN** a passenger sends `DELETE /api/v1/subscriptions/{subscription_id}` for their own subscription
- **THEN** the service responds 204 and the subscription is no longer listed.

#### Scenario: Unknown subscription

- **WHEN** a passenger patches or deletes a `subscription_id` that does not exist
- **THEN** the service responds 404 with error code `SUBSCRIPTION_NOT_FOUND`.

### Requirement: Passenger sets notification preferences

The notification service SHALL let a passenger read and replace their notification preferences:
which channels are enabled and which event categories (`disruption`, `network_change`) interest
them. A passenger who has never set preferences SHALL have every supported channel enabled and
every category selected.

Implements: FR-SUB-03

#### Scenario: Default preferences

- **WHEN** a passenger who has never set preferences sends `GET /api/v1/notification-preferences`
- **THEN** the service responds 200 with channel `in_app` enabled and both event categories selected.

#### Scenario: Replace preferences

- **WHEN** a passenger sends `PUT /api/v1/notification-preferences` with `channels` and `event_categories`
- **THEN** the service responds 200 with the stored preferences
- **AND** a later read returns the same values.

#### Scenario: Unsupported channel or category

- **WHEN** the request names a channel or an event category the service does not support, or has the wrong shape
- **THEN** the service responds 400 with error code `VALIDATION_ERROR` and keeps the previous preferences.

### Requirement: Subscriptions and preferences are private to the account

The notification service SHALL verify the JWT and the `passenger` role itself before any
subscription or preference logic, and SHALL never read or change another account's subscriptions
or preferences.

Implements: NFR-SEC-01, NFR-ARC-04

#### Scenario: Missing or invalid token

- **WHEN** a request has no bearer token, or a token that is malformed, expired or signed with another key
- **THEN** the service responds 401 with error code `UNAUTHENTICATED`.

#### Scenario: Wrong role

- **WHEN** a request carries a valid token whose role is not `passenger`
- **THEN** the service responds 403 with error code `FORBIDDEN`.

#### Scenario: Another passenger's subscription

- **WHEN** a passenger patches or deletes a subscription that belongs to another account
- **THEN** the service responds 404 with error code `SUBSCRIPTION_NOT_FOUND`
- **AND** the other account's subscription is unchanged.

#### Scenario: Database unavailable

- **WHEN** the notification database cannot be reached while handling a request
- **THEN** the service responds 503 with error code `DEPENDENCY_UNAVAILABLE` and makes no partial change.
