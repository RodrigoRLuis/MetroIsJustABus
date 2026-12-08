# Proposal

## Why

Core's network management (#93, `add-network-management` TD-013) makes stop coordinates and line travel times
required. `contracts/README.md` calls that a breaking change, so core writes every `core.stop.*` and
`core.line.*` event with `event_version` 2, using the new data schemas `stop-v2` and `line-v2`. The v1
contracts stay until notification has moved.

Notification's worker loads only the v1 contract of each event type and rejects any other version
(`add-core-event-consumer` TD-002). Its history contract also ties every snapshot to version 1
(`add-notification-history` TD-010). Once core's outbox relay (FEAT-CORE-07) publishes network events, every one
of them would be rejected into `notification.core-events.v1.dlq`. Passengers would then never hear about line
and stop changes (FR-NET-06). The notification owner agreed on #93 to move before the relay publishes.

This change makes notification accept both versions of the six network event types, carries the version of each
event to the code that will store notifications (#44), and lets the history contract serve v2 line and stop
snapshots.

Requirements: FR-NET-06 (Must), FR-NOT-06 (Should), NFR-COM-03 (Must), NFR-COM-06 (Must), NFR-COM-08 (Should),
NFR-SEC-01 (Must), NFR-SEC-08 (Must), NFR-TST-04 (Must), NFR-MNT-03 (Must)

## What Changes

- The worker handles an explicit set of event versions for each type:
  - `core.stop.created`, `.updated` and `.deactivated`, and `core.line.created`, `.updated` and
    `.deactivated`: versions 1 and 2;
  - every other type routed to notification: version 1 only.

  Each message is validated against the contract of its own type and version. A version that notification does
  not handle is still rejected without requeue, with a reason that names the versions it accepts.
- A parsed event carries its `event_version`, so that delivery (#44) can store it in
  `notifications.event_version`.
- `Notification` in `notification-v1.yaml` gains two branches with `event_version` 2: `core.line.updated` and
  `core.line.deactivated` with a `line-v2` snapshot, and `core.stop.updated` and `core.stop.deactivated` with a
  `stop-v2` snapshot. The version 1 branches stay. The history list example shows a v2 line notification.
- `docs/notification.md` and the notification line in `contracts/README.md` describe the versions notification
  handles and serves.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `notifications`: the worker accepts version 2 of the network events next to version 1, and the history
  serves v2 line and stop snapshots. The scenario of `add-core-event-consumer` about a later contract version
  now uses a trip event, because network events are no longer an example of an unhandled version.

## Impact

- **notification** (owner of `notifications`): `notification/events/contract.py` (validators per type and
  version, `Event.event_version`); tests in `notification/tests/`, `tests/test_contracts.py`,
  `tests/integration/test_core_to_notification_events.py` and `testsupport/`. No migration:
  `notifications.event_version` exists since `add-notification-history` (TD-010).
- **contracts/**: `contracts/openapi/notification-v1.yaml` (two new `Notification` branches and one example)
  and the notification line under Versioning in `contracts/README.md`. Core's event and data schemas do not
  change. This is additive for web (#60): a line or stop notification can now carry `event_version` 2 and a
  `line-v2` or `stop-v2` snapshot.
- **core**: no change. It already writes v2 network events (#93). This change depends on #93's contracts.
- **ticketing, web**: no code change. The web owner is asked to look at the contract change.
- **Events**: consumes `core.stop.*` and `core.line.*` v1 and v2, and the other 13 routed types at v1.
  Produces none.
- **Matching (#43)**: its plan reads `stops[].stop_id` from line snapshots, which `line-v2` keeps.
- **Tests**: unit and contract tests; integration tests against a real RabbitMQ and PostgreSQL. Core's
  publisher sends v2 network events to the worker.
- **Deployment configuration**: none. The notification image already copies all of `contracts/` (#102).
