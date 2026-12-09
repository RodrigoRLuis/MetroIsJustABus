# Design

## Context

- `add-network-management` (#93, not merged when planned, merged on 2026-12-08) makes stop coordinates and
  line travel times required. Its TD-013 adds `schemas/stop-v2.schema.json`, `schemas/line-v2.schema.json` and
  the six `core.{stop,line}.{created,updated,deactivated}-v2` event contracts. These have the same
  `x-consumers` (`notification`) and `x-queues` (`notification.core-events.v1`) as v1. Core writes every
  network event as version 2, and the v1 contracts stay unchanged until notification has moved.
- `add-core-event-consumer` (#86) validates each message against `contracts/events/` and loads only the v1
  contract of each type (its TD-002 and task 7.1). On a branch with #93's contracts, all six v1 network
  examples pass, and all six v2 examples are rejected with `event_version: const 1`.
- `add-notification-history` (#84) stores `event_version` with each notification (its TD-010). In
  `notification-v1.yaml`, each snapshot branch is tied to version 1, and `core.line.updated`,
  `.deactivated`, `core.stop.updated` and `.deactivated` use `line-v1` and `stop-v1`.
- Core has no outbox relay yet (FEAT-CORE-07), so no network event has reached notification. Nothing writes
  notifications yet (#44).
- The broker routes by event type, not by version, so v1 and v2 events of one type reach the same queue.

## Goals / Non-Goals

**Goals:**

- Notification processes v2 network events before core's relay publishes them, and keeps accepting v1.
- The version of each event reaches the code that will store notifications (#44).
- The history contract can serve v2 line and stop snapshots.

**Non-Goals:**

- Matching and delivery (#43, #44). This change only makes the version available to them.
- Removing the v1 network contracts. That is core's later change, and it needs no notification change (TD-001).
- Replaying messages from the dead-letter queue. None exist, because nothing has been published.

## Decisions

### TD-001: An explicit set of handled versions per event type

Serves: FR-NET-06, NFR-COM-03, NFR-COM-08, NFR-SEC-08.

`notification/events/contract.py` names the versions it handles. Each of the six `core.stop.*` and
`core.line.*` types has `(1, 2)`, and every other type has `(1,)`. `load_contracts` builds one validator per
type and version, for each contract whose `x-consumers` lists `notification` and whose version is handled.
`parse` picks the validator from the message's `event_type` and `event_version`:

- An unknown type, or one not routed to notification, gets the same reason as before: `event_type is not a
  type notification consumes`.
- An integer version that the type does not handle gets `event_version: const 1` when only one version is
  handled, and `event_version: enum [1, 2]` for the network types. These are schema values, never the
  message's.
- A missing or non-integer `event_version` is checked against the newest handled contract. Its error names the
  rule, for example `(envelope): required event_version`.

A handled version without a contract file is skipped. When core later removes the v1 network contracts, the
worker loads v2 only, without a code change. Each type still needs at least one contract to be consumed.

Service code does not change. It reads `line_id`, `stop_id` and the envelope, and v2 keeps them.

- **Accept every version whose contract lists notification.** Rejected: a future v2 of a trip event would be
  accepted before notification can read its data. This is the problem `add-core-event-consumer` 7.1 fixed.
- **Only v2 for the network types.** Rejected by the notification owner: a v1 event, from a test or a replay,
  would be dead-lettered although its contract still exists. Accepting both costs one entry in the set.
- **The newest version of each type only.** Rejected: same as above, and it would silently drop v1 whenever
  core adds a version.

### TD-002: The parsed event carries its version

Serves: FR-NOT-06, NFR-COM-08.

`Event` gains `event_version`. Delivery (#44) stores it in `notifications.event_version`
(`add-notification-history` TD-010). Without it, delivery could not tell a `line-v1` snapshot from a
`line-v2` one.

- **Read the version from the snapshot's shape.** Rejected for the reasons in `add-notification-history`
  TD-010.

### TD-003: The history contract gains v2 branches, and v1 stays

Serves: FR-NOT-06, NFR-COM-03, NFR-COM-08.

`Notification.oneOf` in `notification-v1.yaml` gains two branches with `event_version: {const: 2}`:
- `core.line.updated` and `core.line.deactivated` with `line-v2`;
- `core.stop.updated` and `core.stop.deactivated` with `stop-v2`.

The version 1 branches stay. Creations never notify (`add-notification-history` TD-003), so they get no
branch. The list example gains a v2 line notification, newer than the existing item, so the example's
`next_cursor` still points at the page's last item.

For web (#60) this is additive: a line or stop notification may now have `event_version` 2, and its snapshot
then has `travel_minutes` on each stop or a required `latitude` and `longitude`. Web can render both from the
same fields.

- **Replace the v1 line and stop branches.** Rejected: the worker still accepts v1 (TD-001), so a v1
  notification could be stored and then fail the contract.
- **A snapshot that accepts any line or stop version.** Rejected: web would get no checked shape.

### TD-004: Built on #93's branch until #93 merges

Serves: NFR-COM-08.

The v2 contracts exist only on #93's branch. This branch starts from #86's branch, which holds #81 and #84,
and merges #93's branch. In that merge, `tests/test_contracts.py` keeps #81's notification token test and
#93's error code helpers. The pull request opens after #93 merges, so it never shows #93's changes. After
#93's squash-merge, `main` is merged into this branch. That merge removes the unarchived
`openspec/changes/add-network-management/` folder this branch got from #93's branch, because `main` holds the
archived copy.

Changed while applying: #93 was squash-merged on 2026-12-08 as `e1c2837`, whose tree is identical to
`de17f8f`, the commit this branch had merged, and without archiving `add-network-management`. `main` holds
that change unarchived too, so the folder stays, and the merge of `main` (through #86's branch) changed no
file.

The MODIFIED requirement needs the `notifications` spec in `openspec/specs/`. It is created when #84 and #86
archive, and both merge before this change. Changed while applying: #84 and #86 merged and archived on
2026-12-08, so `main` has the requirement this change modifies.

- **Tasks inside #84 and #86.** Rejected by the notification owner: those PRs would carry #93's changes and
  could not merge before it.
- **Wait for #93 to merge.** Rejected: the work can be done and checked now, and the relay date is open.

## Cross-component interactions

- **core → broker → notification (events, asynchronous).** Core's network edits must not wait for
  notification (NFR-COM-04).
  - Contracts: `contracts/events/core.stop.*-v1` and `-v2`, and `core.line.*-v1` and `-v2`.
  - Timeouts, retries and broker or database outages behave as in `add-core-event-consumer` TD-005: events
    wait in the queue.
  - Duplicates are recorded in `processed_events` (NFR-COM-06).
  - Consistency: one transaction per event, as in `add-core-event-consumer` TD-003.
- **web → notification (REST, synchronous).** History reads are unchanged, apart from the additive contract
  branches (TD-003).

## Data

No new data and no migration. `notifications.event_version` (`add-notification-history` TD-010),
`processed_events` and `latest_changes` already hold everything. A v2 network event updates the same
`latest_changes` row as a v1 event of the same line or stop. Lifecycle and retention are unchanged.

## Risks / Trade-offs

- [#93 changes before it merges] → Merge #93's branch again. The contract and event tests check the v2
  schemas directly, so a change to them shows up as a failing test.
- [The archive order is wrong] → `openspec validate` reports that the MODIFIED delta needs the
  `notifications` spec. The order is #81, #84, #86, then this change, and the pull request records it.
- [Core's relay publishes before this change is deployed] → Every network event is dead-lettered, not lost.
  After this change is deployed, an operator can move them back to the queue.

## Migration Plan

1. Merge #81, #84, #86 and #93 into `main`, then merge `main` into this branch and open the pull request.
   Changed while applying: the pull request opened once #93 had merged, stacked on #86's branch and targeting
   `main` so that CI runs. It merges after #81, #84 and #86, with `main` merged into this branch after each.
2. Deploy notification before core's outbox relay (FEAT-CORE-07) publishes network events.
3. Rollback: redeploy the previous notification image. Network v2 events are then dead-lettered again, and
   none are lost. No data changes, so the database needs no rollback.
