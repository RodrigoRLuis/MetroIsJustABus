# Proposal

## Why

Passengers can subscribe to lines, stops and trips (#81), notification keeps their history (#84), and a worker
consumes core's events without losing or repeating them (#86). Nothing connects the two yet: a consumed change
reaches nobody. This change implements issues #43 (FEAT-NOT-04, resolve affected subscribers) and #44
(FEAT-NOT-05, deliver notifications) together, because under ADR-007 delivery is storing the notification for
the passenger's account, which the same transaction that matches the change can do.

#43 requires an open decision of the project context to be settled with the core owner: how notification learns
the line, stop and trip relations it needs for indirect matches, without calling core. This change proposes
ADR-011: match only on the relations that core's events already carry. Trip events carry the trip's line and
stops, disruption events carry their expanded `line_ids`, `stop_ids` and `trip_ids`, line events carry the stop
sequence, and schedule events carry the line. No local copy of the network and no contract change are needed.
The core owner agreed to it on #43 before implementation started.

Requirements: FR-NOT-01 (Must), FR-NOT-02 (Must), FR-NOT-03 (Must), FR-NOT-04 (Should), FR-NOT-05 (Must),
FR-SUB-03 (Must), NFR-REL-01 (Must), NFR-COM-06 (Must), NFR-PRF-03 (Should), NFR-SEC-06 (Must),
NFR-OBS-01 (Must), NFR-DAT-03 (Must)

## What Changes

- When the worker accepts a fresh change (not a duplicate, not stale), it resolves the affected passengers from
  the ids the event's data names:
  - a trip event: subscribers of the trip, of its line, and of every stop it serves or is diverted to;
  - a disruption event: subscribers of every line, stop and trip in its expanded scope;
  - a schedule event: subscribers of its line;
  - a line event: subscribers of the line and of every stop in its sequence;
  - a stop event: subscribers of the stop.
- A trip event caused by a disruption (`cause_disruption_id` set) notifies nobody on its own. The disruption's
  own event already reaches every subscriber in its expanded scope, which includes that trip, so one disruption
  is one relevant change (core TD-012, FR-NOT-03).
- Only active subscriptions match, and each passenger's preferences apply: the change's event type of interest
  (`delay`, `cancellation`, `diversion`, `schedule_change`, mapped as #81's TD-003 records) must be one the
  passenger wants. A passenger without stored preferences wants all four.
- Each matched passenger gets one notification in `notifications`, written in the same transaction that records
  the event as processed. A passenger who matches through several subscriptions still gets one, and a redelivered
  event adds none, because of the existing `UNIQUE (account_id, event_id)`. The notification's snapshot is the
  event's data, unchanged, so the history API of #84 shows it without any change.
- Failures keep the worker's policy from #86, which ADR-007 sets for delivery: 2 s per database attempt, retries
  after 1, 2, 4 and 8 s, then the event goes back to the queue and the worker exits to restart. Matching and
  delivery are retried together with the event, so a change is never lost and never delivered twice.
- The worker's log line for an accepted change states how many notifications it delivered, never to whom.

## Capabilities

### New Capabilities

None. `notifications` is created by `add-notification-history` (#84), which merges first.

### Modified Capabilities

- `notifications`: adds matching of a consumed change to subscribers, including indirect matches, the
  application of preferences, and in-app delivery at most once per change with its status and retries.

## Impact

- **notification** (owner of `notifications`): matching rules in `notification/events/` (a pure function from
  an event to the targets it names and its event type of interest), delivery in the event repository (one
  `INSERT ... SELECT` per change), the worker's outcome log, unit and integration tests. No new migration: the
  tables and the `(target_type, target_id)` index of #81 and #84 already serve the query.
- **core**: no code change. The decision relies on what core's events carry (TD-012 of
  `add-core-schema-and-contracts`). The core owner agreed to ADR-011 on #43 on 2026-12-08 and confirmed both
  assumptions: a disruption's `trip_ids` hold every trip whose events carry its `cause_disruption_id`, and
  `core.trip.updated` is written only for a capacity change, so it notifies nobody.
- **ticketing, web**: no change. Web's notification screen (#60) reads the history API of #84, which these
  notifications fill.
- **contracts/**: no change. The `Notification` schema of `notification-v1.yaml` already ties each snapshot to
  core's data schema by `change_type` and `event_version` (#84, TD-010).
- **Events**: consumes the same 19 event types as #86. Produces none.
- **Migrations**: none.
- **ADRs**: new `docs/adr/011-matching-from-event-relations.md`, Accepted on 2026-12-08 after the core owner
  agreed on #43. It was approved there as ADR-010, the next number after #91's ADR-009, and is ADR-011 since
  #126 gave 010 to staff ticket consultation on `main` first (task 6.4).
- **Tests**: unit tests for the matching rules; integration tests against a real PostgreSQL and RabbitMQ for
  direct, indirect and non-matching changes, preferences, paused subscriptions, duplicates, a stale change, a
  database outage and a restart; an end-to-end test from core's publisher to the passenger's history.
- **Deployment configuration**: none.
- **Project context**: `openspec/config.yaml` lists the matching decision (ADR-011) instead of the open
  decision it settles.
- **Documents**: `docs/notification.md` (matching rules, delivery, what a passenger receives) and ADR-011.
