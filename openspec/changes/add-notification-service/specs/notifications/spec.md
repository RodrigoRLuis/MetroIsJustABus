# Spec Delta

## Purpose

Turns the changes published by core into notifications for the passengers they affect: consuming
events, matching them to subscribers, delivering each notification once, and keeping its history
and delivery status.

## ADDED Requirements

### Requirement: Relevant changes are matched to affected passengers

The notification service SHALL treat a core event as a relevant change when its type belongs to
category `disruption` or `network_change`, and SHALL determine the affected passengers by matching
every line, stop and trip the event names in its `data` against active subscriptions. A match on a
related entity (for example a line subscription and a trip event that names that line) counts.

Implements: FR-NOT-01, NFR-ARC-04

#### Scenario: Direct match

- **WHEN** core publishes a disruption event naming trip T and a passenger is subscribed to trip T
- **THEN** a notification is created for that passenger.

#### Scenario: Indirect match

- **WHEN** core publishes a trip cancellation naming trip T, its line L and its stops, and a passenger is subscribed only to line L or to one of those stops
- **THEN** a notification is created for that passenger.

#### Scenario: No match

- **WHEN** an event names only lines, stops and trips nobody is subscribed to
- **THEN** no notification is created and the event is recorded as processed.

#### Scenario: Paused subscription

- **WHEN** the only matching subscription is not active
- **THEN** no notification is created for that passenger.

#### Scenario: Event that is not a relevant change

- **WHEN** core publishes an event whose type is in neither category
- **THEN** the event is recorded as processed and creates no notification.

#### Scenario: Notification never calls core

- **WHEN** an event lacks the relations needed for an indirect match
- **THEN** the service matches on the entities the event does name and makes no request to core.

### Requirement: Preferences decide channels and categories

The notification service SHALL create a notification only for the channels the passenger has
enabled and only when the event's category is among the passenger's event categories of interest.

Implements: FR-NOT-02, FR-SUB-03

#### Scenario: Channel enabled

- **WHEN** a matching passenger has channel `in_app` enabled and the category selected
- **THEN** one `in_app` notification is created and delivered to that passenger.

#### Scenario: Channel disabled

- **WHEN** a matching passenger has disabled channel `in_app`
- **THEN** no notification is created for that passenger.

#### Scenario: Category not of interest

- **WHEN** a matching passenger has selected only `disruption` and the event's category is `network_change`
- **THEN** no notification is created for that passenger.

### Requirement: At most one notification per change and channel

The notification service SHALL create and deliver at most one notification per passenger, event
and channel, however many of the passenger's subscriptions match and however many times the event
or the delivery is repeated.

Implements: FR-NOT-03, NFR-REL-01, NFR-COM-06

#### Scenario: Duplicate event delivery

- **WHEN** the broker delivers an event whose `event_id` was already processed
- **THEN** the service acknowledges it without creating or delivering any notification.

#### Scenario: Several subscriptions match one event

- **WHEN** a passenger is subscribed to both the line and a stop named by the same event
- **THEN** that passenger gets exactly one notification per channel for that event.

#### Scenario: Concurrent workers

- **WHEN** two worker instances process the same event or pick up the same pending notification at the same time
- **THEN** exactly one notification exists and it is delivered once.

### Requirement: Stale updates are ignored

The notification service SHALL tolerate out-of-order delivery: when an event about a given entity
arrives with an `occurred_at` older than an event already processed for that same entity, the
service SHALL record it as processed and create no notification.

Implements: NFR-REL-06

#### Scenario: Older update arrives late

- **WHEN** an update to disruption D with `occurred_at` 10:00 arrives after one with `occurred_at` 10:05 was processed
- **THEN** no notification is created for the 10:00 update.

#### Scenario: Newer update arrives in order

- **WHEN** an update to disruption D arrives with a later `occurred_at` than the last one processed
- **THEN** it is matched and notified normally.

### Requirement: Delivery status is recorded and failures are retried

The notification service SHALL record the delivery status of every notification (`pending`,
`delivered` or `failed`) with its attempt count, and SHALL retry a failed delivery after 1, 2, 4
and 8 seconds, giving each attempt at most 2 seconds, before marking it `failed`.

Implements: FR-NOT-04, NFR-COM-05, NFR-DAT-03

#### Scenario: Successful delivery

- **WHEN** a pending notification is delivered through its channel
- **THEN** its status becomes `delivered` and `delivered_at` is recorded in UTC.

#### Scenario: Transient delivery failure

- **WHEN** a delivery attempt fails or times out and fewer than four retries have been used
- **THEN** the notification stays `pending`, its attempt count increases and the next attempt is scheduled after the next backoff interval.

#### Scenario: Retries exhausted

- **WHEN** the fourth retry also fails
- **THEN** the notification becomes `failed`, keeps the last error code and is not attempted again.

#### Scenario: Worker restarts during delivery

- **WHEN** the worker stops between picking up a notification and recording the outcome
- **THEN** the notification is still `pending` after restart and is delivered once.

#### Scenario: Retry across a daylight-saving change

- **WHEN** a retry is scheduled across the `Europe/Lisbon` clock change or across midnight
- **THEN** the interval between attempts is still the configured number of seconds, because scheduling uses UTC instants.

### Requirement: Changes are not lost while notification is unavailable

The notification service SHALL acknowledge an event only after its outcome is durably stored, so
that events published while the worker, its database or the broker connection is unavailable are
processed after recovery, and SHALL recover without manual intervention.

Implements: FR-NOT-05, NFR-AVL-01, NFR-AVL-04, NFR-TST-06

#### Scenario: Worker down while core publishes

- **WHEN** core publishes relevant events while the notification worker is stopped, and the worker later starts
- **THEN** every one of those events is processed and its affected passengers are notified.

#### Scenario: Database failure during processing

- **WHEN** storing the outcome of an event fails
- **THEN** nothing is stored for that event, it is not acknowledged, and it is processed in full when redelivered.

#### Scenario: Broker unavailable

- **WHEN** the broker cannot be reached
- **THEN** the worker retries the connection with backoff until it succeeds, keeps delivering pending notifications meanwhile, and the notification REST API stays available.

#### Scenario: Malformed event

- **WHEN** a message is not valid JSON or lacks a required envelope field
- **THEN** the worker rejects it without requeueing, logs the reason without the message body, and continues with the next message.

### Requirement: Passenger consults notification history and status

The notification service SHALL let an authenticated passenger list their own notifications, newest
first and paginated, and read one of them, including its event type, category, the event's data,
channel, delivery status and timestamps in UTC. Notifications SHALL be retained as history and
never deleted or overwritten by later events.

Implements: FR-NOT-06, FR-HIS-01, NFR-DAT-01, NFR-SEC-01

#### Scenario: List history

- **WHEN** a passenger sends `GET /api/v1/notifications`
- **THEN** the service responds 200 with that passenger's notifications only, newest first, at most `limit` items starting at `offset`.

#### Scenario: Read one notification

- **WHEN** a passenger sends `GET /api/v1/notifications/{notification_id}` for their own notification
- **THEN** the service responds 200 with the notification and its delivery status.

#### Scenario: History survives later changes

- **WHEN** a disruption a passenger was notified about is later updated or resolved
- **THEN** the earlier notification is still returned unchanged, next to any new one.

#### Scenario: Invalid pagination

- **WHEN** `limit` is not between 1 and 100 or `offset` is negative or not a number
- **THEN** the service responds 400 with error code `VALIDATION_ERROR`.

#### Scenario: Missing or invalid token

- **WHEN** the request has no valid bearer token
- **THEN** the service responds 401 with error code `UNAUTHENTICATED`.

#### Scenario: Wrong role

- **WHEN** the token's role is not `passenger`
- **THEN** the service responds 403 with error code `FORBIDDEN`.

#### Scenario: Another passenger's notification

- **WHEN** a passenger requests a `notification_id` that belongs to another account or does not exist
- **THEN** the service responds 404 with error code `NOTIFICATION_NOT_FOUND`.
