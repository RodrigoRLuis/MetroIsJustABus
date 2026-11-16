# ADR-004: Notification Matching Data and Channels

- Status: Proposed (decided for `add-notification-service` on 2026-11-15; awaiting confirmation by
  the core owner, because it constrains core's events)
- Date: 2026-11-15

## Context

Notification never calls core and never reads its database (ADR-001). To notify passengers of a
change it needs two things core owns: which lines, stops and trips a change affects, including
related ones (FR-NOT-01, "indirect matches"), and how to reach the passenger (FR-ACC-03). The
project context listed both as open decisions, together with the choice of channels.

## Decision

### Relations are carried in core events

Every core event that describes a change names every entity it affects in `data`, using these
field names:

| Field | Type | Meaning |
|---|---|---|
| `line_id`, `stop_id`, `trip_id` | UUID | The entity the event is about |
| `line_ids`, `stop_ids`, `trip_ids` | array of UUID | Other affected entities |

Notification matches the union of these references against subscriptions. It does not know event
types individually. Example: `core.trip.cancelled` carries `trip_id`, plus `line_id` and
`stop_ids` so that passengers subscribed to the trip's line or stops are notified.

The fields notification reads are specified in
`contracts/events/notification-consumed-event-v1.schema.json`. Adding one of these optional fields
to an event keeps its `event_version`.

### One channel for now: `in_app`

A notification is a record in the notification database that the web app reads through
`GET /api/v1/notifications`. No contact data is needed, so notification stores only the account
id.

### Conditions for adding a channel later

- A channel that needs contact data requires a new decision on how that data reaches
  notification (most likely `core.account.*` events feeding a local copy).
- A channel with an external effect must send `notification_id` as its `Idempotency-Key`, so a
  retry after a crash cannot deliver twice (FR-NOT-03).

## Alternatives considered

- **Local copy of lines, stops and trips fed by events.** Rejected: needs network events core does
  not publish yet and a backfill path notification is not allowed to have.
- **Relations stored with the subscription at subscribe time.** Rejected: stale after a network
  change, and it trusts the client for data core owns.
- **Email as a second channel now.** Rejected: needs contact data and a mail server before
  Milestone 2.

## Consequences

- Core decides what a change affects. If an event omits related entities, only direct subscribers
  are notified; nothing fails.
- Events get slightly larger (a trip's stop list).
- Passengers see notifications only when they open the web app, until another channel is added.
