# Proposal

## Why

Core's schedules and trips (#98, `add-schedules-and-trips` TD-012) remove `outdated` from the schedule summary.
`contracts/README.md` calls removing a required field a breaking change, so core writes `core.schedule.published`
and `core.schedule.withdrawn` with `event_version` 2, using the new data schema `schedule-summary-v2`. The v1
contracts stay until notification has moved, and core never writes a v1 schedule event.

Notification's worker names the versions it handles per event type (`accept-network-events-v2` TD-001): versions
1 and 2 for the network events, version 1 for the rest. Once core's outbox relay (FEAT-CORE-07) publishes, every
schedule event would be rejected into `notification.core-events.v1.dlq`. Passengers would then never hear about
schedule changes (FR-NET-06). The core owner asked on 2026-12-08 for this change to merge together with #98, as
#106 did for the network events.

This change makes notification accept both versions of the two schedule event types, and lets the history
contract serve v2 schedule snapshots. NFR-MNT-03 is documentation upkeep: the documentation task (4.1) carries
it, and no spec requirement does.

Requirements: FR-NET-06 (Must), FR-NOT-06 (Should), NFR-COM-03 (Must), NFR-COM-06 (Must), NFR-COM-08 (Should),
NFR-SEC-01 (Must), NFR-SEC-08 (Must), NFR-TST-04 (Must), NFR-MNT-03 (Must)

## What Changes

- The worker handles versions 1 and 2 of `core.schedule.published` and `core.schedule.withdrawn`, next to the
  six network event types. Each message is still validated against the contract of its own type and version,
  and any other version is rejected without requeue, with the reason `event_version: enum [1, 2]`.
- `Notification` in `notification-v1.yaml` gains a branch with `event_version` 2 for `core.schedule.published`
  and `core.schedule.withdrawn`, with a `schedule-summary-v2` snapshot. The version 1 branch stays.
- `docs/notification.md` and the notification line in `contracts/README.md` describe the versions notification
  handles and serves.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `notifications`: the worker accepts version 2 of the schedule events next to version 1, and the history
  serves v2 schedule snapshots.

## Impact

- **notification** (owner of `notifications`): `notification/events/contract.py` (the handled versions); tests in
  `notification/tests/` and `tests/integration/test_core_to_notification_events.py`. The contract check is the
  existing snapshot schema test of #106 in `tests/test_contracts.py`, which this change does not edit.
  No migration: `notifications.event_version` exists since `add-notification-history` (TD-010).
- **contracts/**: `contracts/openapi/notification-v1.yaml` (one new `Notification` branch) and the notification
  line under Versioning in `contracts/README.md`. Core's event and data schemas do not change. This is additive
  for web: a schedule notification can now carry `event_version` 2 and a `schedule-summary-v2` snapshot.
- **core**: no change. #98 writes v2 schedule events. This change depends on #98's contracts.
- **ticketing, web**: no code change. The web owner is asked to look at the contract change.
- **Events**: consumes `core.schedule.*`, `core.stop.*` and `core.line.*` at v1 and v2, and the other 11 routed
  types at v1. Produces none.
- **Matching (#43)**: its plan reads `line_id` from schedule snapshots, which `schedule-summary-v2` keeps.
- **Tests**: unit and contract tests; integration tests against a real RabbitMQ and PostgreSQL, with core's
  publisher sending v2 schedule events to the worker.
- **Deployment configuration**: none. The notification image already copies all of `contracts/`.
