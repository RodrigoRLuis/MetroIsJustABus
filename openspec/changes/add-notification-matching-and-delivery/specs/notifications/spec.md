# Spec Delta

## ADDED Requirements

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
delivered after recovery. Under nominal conditions a change SHALL be delivered within 60 s.

Implements: FR-NOT-04, FR-NOT-05, NFR-PRF-03, NFR-DAT-03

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
- **WHEN** core publishes a change that matches a passenger
- **THEN** `delivered_at` is less than 60 s after the event's `occurred_at`, both compared as UTC instants.

### Requirement: Delivery logs without personal data

The worker SHALL log each accepted change with the number of notifications it delivered and the event's
`correlation_id`, and SHALL NOT log account ids.

Implements: NFR-OBS-01, NFR-SEC-06

#### Scenario: Accepted change logged

- **WHEN** a change is delivered to two passengers
- **THEN** the worker logs one JSON line with outcome `accepted`, the count `2` and the event's
  `correlation_id`, and no account id appears in the logs.
