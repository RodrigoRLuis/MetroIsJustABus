# Spec Delta

## ADDED Requirements

### Requirement: Operator replay of dead-lettered events

An operator-run tool SHALL list the events in a consumer's dead-letter queue without removing them, and replay all of them or one `event_id` on request. A replayed event SHALL go only to that consumer's primary queue, with its original body and message properties, and without `expiration`, `retry_count` or dead-letter history. Nothing SHALL replay events automatically.

Implements: NFR-COM-05, NFR-COM-06, NFR-REL-02, NFR-OBS-05

#### Scenario: List dead-lettered events

- **WHEN** an operator lists `notification.core-events.v1.dlq`
- **THEN** the tool prints, for each message, its `event_id`, `event_type`, `correlation_id`, `retry_count` and dead-letter reason, without any credential
- **AND** the dead-letter queue still holds the same messages in the same order

#### Scenario: Replay reaches its own consumer only

- **WHEN** an operator replays a dead-lettered `core.trip.cancelled` event from `notification.core-events.v1.dlq`
- **THEN** the event appears in `notification.core-events.v1` with its original body and `event_id`
- **AND** `ticketing.core-events.v1` receives no copy
- **AND** the message is gone from the dead-letter queue

#### Scenario: Replayed event gets the full retry budget

- **WHEN** an event dead-lettered after its fourth retry (`retry_count` 4) is replayed
- **THEN** the replayed event in the primary queue carries no `retry_count`, `expiration` or dead-letter headers
- **AND** if the consumer fails on it again, the event is retried with backoff instead of going straight back to the dead-letter queue

#### Scenario: Replay of a single event

- **WHEN** an operator replays one `event_id` from a dead-letter queue that holds several events
- **THEN** only that event is replayed, and the others stay in the dead-letter queue in their original order

#### Scenario: Replayed event already processed

- **WHEN** a replayed event has an `event_id` the consumer already processed, or is older than the newest change the consumer holds for that resource
- **THEN** the consumer acknowledges it without applying it again

### Requirement: Dead-lettered event removed only after confirmed replay

The replay tool SHALL remove a message from the dead-letter queue only after the broker confirms its replay. It SHALL exit non-zero, naming the `event_id`, and leave every unconfirmed message in the dead-letter queue when the broker is unreachable or does not confirm the replay.

Implements: NFR-REL-02, NFR-COM-05, NFR-COM-06

#### Scenario: Broker down during replay

- **WHEN** the broker is unreachable or does not confirm a replayed event
- **THEN** the tool exits with a non-zero status and an error naming the `event_id`
- **AND** that event is still in the dead-letter queue

#### Scenario: Tool stopped between confirm and removal

- **WHEN** the tool stops after the broker confirmed a replay and before the dead-letter message was removed
- **THEN** the event is both in the primary queue and still in the dead-letter queue
- **AND** replaying it again is applied by the consumer at most once, because the consumer deduplicates on `event_id`
