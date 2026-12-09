# Design

## Context

`NotificationsPage` picks each notification's sentence from `change_type` through `SENTENCE_KEY`. Since #129, `core.trip.reinstated` arrives with `event_type` `cancellation` or `schedule_change` (TD-003 of `add-notification-matching-and-delivery`). See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- A reinstated trip's sentence says whether the trip runs.

**Non-Goals:**
- Reading the trip snapshot's `status` in web. Notification already turned it into `event_type`, and the contract documents `event_type`.
- Removing `notify.change.trip.updated`.

## Decisions

### TD-001: `core.trip.reinstated` reads `event_type`; every other change type keeps its one sentence

A `sentenceKey(notification)` function:
- returns `notify.change.trip.reinstatedCancelled` for `core.trip.reinstated` with `event_type` `cancellation`;
- returns `notify.change.trip.reinstated` ("A trip you follow runs again.") for any other `core.trip.reinstated`;
- otherwise looks the key up by `change_type`, as before.

An `event_type` other than `cancellation` reads as running again: that is how notification defines `schedule_change` for this change type, and it never sends a disruption type here. Serves FR-NOT-02, FR-NOT-06 and NFR-MNT-02.

- Rejected: reading `snapshot.status`. It repeats notification's rule in web, and the two could drift.
- Rejected: one neutral sentence ("A trip you follow changed"). Passengers would have to open the trip to learn whether it runs.

### Interactions across components

| Interaction | Mode, and why | Contract | Timeout / retries | Dependency down | Duplicates | Consistency |
|-------------|---------------|----------|-------------------|-----------------|------------|-------------|
| web -> notification: history read | unchanged from `add-web-subscription-screens` | `contracts/openapi/notification-v1.yaml` | unchanged | unchanged | unchanged | unchanged |

### Data

None.

## Risks / Trade-offs

- [Notification later sends another `event_type` for a reinstated trip] → It reads as running again, which is what every non-cancelled reinstatement means today. A contract change would update this mapping.

## Migration Plan

None: this is a web-only release. Rolling back redeploys the previous web image.

## Open Questions

None.
