# Spec Delta

## ADDED Requirements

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
