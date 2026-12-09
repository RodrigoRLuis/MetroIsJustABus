# Design

## Context

- `add-schedules-and-trips` (#98, not merged when planned) removes `outdated` from the schedule summary. Its
  TD-012 adds `schemas/schedule-summary-v2.schema.json` and the `core.schedule.{published,withdrawn}-v2` event
  contracts, with the same `x-consumers` (`notification`) and `x-queues` (`notification.core-events.v1`) as v1.
  Core writes both schedule events as version 2. The v1 contracts stay unchanged until notification has moved.
- `accept-network-events-v2` (#106, merged and archived on 2026-12-08) made the worker name the versions it
  handles per event type (its TD-001): `(1, 2)` for the six network types, `(1,)` for every other type. On a
  branch with #98's contracts, the v2 schedule examples are rejected with `event_version: const 1`. Every unit
  and contract test still passes there, because none of them sends a v2 schedule event.
- In `notification-v1.yaml`, the schedule branch of `Notification` is tied to version 1 and `schedule-summary-v1`.
  `tests/test_contracts.py` (#106) requires one branch for each change type and version the worker handles.
- Core has no outbox relay yet (FEAT-CORE-07), so no schedule event has reached notification. Nothing writes
  notifications yet (#44).
  - Update after #122 (2026-12-09): core's outbox dispatcher now exists, and since #98 core writes its schedule
    events at version 2. So the risk "Core's relay publishes before this change is deployed" is live on `main`
    until this change is deployed, and step 2 of the Migration Plan can no longer be kept. The schedule events
    dead-lettered meanwhile wait in `notification.core-events.v1.dlq`. Nothing replays them, and
    `docs/broker-topology.md` describes how to inspect and purge that queue but not how to move messages back,
    so they must not be purged until someone decides what to do with them. The rest of this document keeps the
    reasoning from planning time (`review.md`, Drift found while applying; task 7.2).
- On #98's branch at `5e9c416`, the schedule events are the only types routed to notification with a new
  version. `core.trip.scheduled-v1` changes too, but it is routed only to ticketing. The core owner asked on
  2026-12-08 for this change to merge together with #98.

## Goals / Non-Goals

**Goals:**

- Notification processes v2 schedule events before core's relay publishes them, and keeps accepting v1.
- The history contract can serve v2 schedule snapshots.

**Non-Goals:**

- Matching and delivery (#43, #44). They read `line_id`, which both versions carry.
- Removing the v1 schedule contracts. That is core's later change, and it needs no notification change, as for
  the network events (`accept-network-events-v2` TD-001).
- A check that fails when core adds an event version notification does not handle. It would make core's pull
  request fail until notification moves, so it needs the team's agreement first.

## Decisions

### TD-001: Schedule events join the types handled at versions 1 and 2

Serves: FR-NET-06, NFR-COM-03, NFR-COM-08, NFR-SEC-08.

`notification/events/contract.py` adds `SCHEDULE_EVENT_TYPES` (`core.schedule.published`,
`core.schedule.withdrawn`) and handles `(1, 2)` for them, as for `NETWORK_EVENT_TYPES`. Everything else is #106's
mechanism, unchanged: validators keyed by type and version, the event's own `event_version` picks the contract,
an unhandled version is rejected with `event_version: enum [1, 2]`, and a handled version without a contract is
skipped. A v2 schedule event updates the same `latest_changes` row as a v1 event of the same schedule.

- Rejected: **one tuple for every type with a version 2.** The network and schedule types moved for different
  reasons, in different pull requests (#93 and #98), and the comment on each tuple records why.
- Rejected: **deriving the handled versions from the contract files.** #106's TD-001 already rejected it: a new
  file must not make events acceptable before notification handles them.

### TD-002: The history contract adds a v2 schedule branch next to v1

Serves: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01.

`Notification` in `notification-v1.yaml` gains a branch for `core.schedule.published` and
`core.schedule.withdrawn` with `event_version` 2 and a `schedule-summary-v2` snapshot. The v1 branch stays,
because the worker still accepts v1, and `tests/test_contracts.py` requires a branch for each handled pair. The
change is additive for web: a v2 schedule notification is a new kind of item, and v1 items are unchanged.

- Rejected: **a v2 branch only, since core never writes v1 schedule events.** The worker accepts v1 until core
  removes its contract, and the contract must describe every notification the worker can lead to.

### TD-003: Built on #98's branch until #98 merges

Serves: NFR-MNT-03.

The v2 schedule contracts exist only on #98's branch. This branch starts from `main` and merges #98's branch at
`5e9c416` (`bc2f444`). The pull request targets `main`, so CI runs, and merges right after #98, as the core
owner asked. If #98 changes its schedule contracts before merging, this branch merges it again.

- Rejected: **copying #98's schema files here.** Two pull requests would add the same files, and they could
  drift.

## Cross-component interactions

- **core → broker → notification (events, asynchronous).** Core's schedule edits must not wait for notification
  (NFR-COM-04).
  - Contracts: `contracts/events/core.schedule.*-v1` and `-v2`.
  - Timeouts, retries and broker or database outages behave as in `add-core-event-consumer` TD-005: events wait
    in the queue.
  - Duplicates are recorded in `processed_events` (NFR-COM-06).
  - Consistency: one transaction per event, as in `add-core-event-consumer` TD-003.
- **web → notification (REST, synchronous).** History reads are unchanged, apart from the additive contract
  branch (TD-002).

## Data

No new data and no migration. `notifications.event_version`, `processed_events` and `latest_changes` already
hold everything. Lifecycle and retention are unchanged.

## Risks / Trade-offs

- [#98 changes its schedule contracts before it merges] → Merge #98's branch again. The contract and event tests
  read the v2 schemas directly, so a change shows up as a failing test.
- [This pull request merges before #98] → It would bring #98's code to `main` without #98's approval. The pull
  request states that it merges after #98.
- [Core's relay publishes before this change is deployed] → Every schedule event is dead-lettered, not lost.
  After this change is deployed, an operator can move them back to the queue.

## Migration Plan

1. Open the pull request against `main`, stacked on #98. Merge #98, then merge `main` into this branch, then merge
   this pull request.
2. Deploy notification before core's outbox relay (FEAT-CORE-07) publishes schedule events.
3. Rollback: redeploy the previous notification image. v2 schedule events are then dead-lettered again, and none
   are lost. No data changes, so the database needs no rollback.
