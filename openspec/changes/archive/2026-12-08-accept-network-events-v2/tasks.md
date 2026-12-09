# Tasks

Assumptions recorded while planning (confirm in review):

- #93 (`add-network-management`) merges with `stop-v2`, `line-v2` and the six v2 network event contracts as
  they are on its branch at `de17f8f`. This branch merges #93's branch until then (TD-004).
- #81, #84 and #86 merge before this change, so `notifications` exists in `openspec/specs/` when this change
  archives. Confirmed: all three merged on 2026-12-08, archived, and `main` is merged here (`ce3bdcc`).
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL` and a real
  RabbitMQ 4 with the Management API through `TEST_RABBITMQ_URL` and `RABBITMQ_MANAGEMENT_URL`.

## 1. History contract

- [x] 1.1 Add the `event_version` 2 branches for `core.line.updated` and `.deactivated` (`line-v2`) and
  `core.stop.updated` and `.deactivated` (`stop-v2`) to `Notification` in `contracts/openapi/notification-v1.yaml`.
  Update the `event_version` description, and add a v2 line notification to the list example, newer than the
  existing item. Name the v2 snapshots in the notification line under Versioning in `contracts/README.md`.
  Extend `tests/test_contracts.py`:
  - every branch's snapshot is the data schema of its change type at its version;
  - the v1 branches cover every change type;
  - the v2 branches cover exactly the four notifying network types.

  Verify: `python -m pytest -q tests/test_contracts.py -k notification` passes with
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` and
  `test_nfr_com_03_notification_example_snapshots_match_core_schemas`. With the v2 line branch pointing at
  `line-v1`, the first one fails. Changed while applying: the plan said both fail, but `line-v1` allows fields
  it does not define, so a v2 snapshot also follows it and the example test passes. (Refs: FR-NOT-06,
  NFR-COM-03, NFR-COM-08, TD-003)

## 2. Worker

- [x] 2.1 In `notification/events/contract.py`:
  - name the handled versions per type: `(1, 2)` for `core.stop.*` and `core.line.*`, `(1,)` for the rest;
  - key the validators by type and version;
  - pick the validator from `event_type` and `event_version`, with the reasons of TD-001;
  - add `event_version` to `Event`.

  `testsupport/core_events.core_event` takes a version. Move the later-version tests of
  `add-core-event-consumer` 7.1 to `core.trip.updated`. Verify: `notification/tests/test_event_contract.py`
  passes with:
  - `test_fr_net_06_v2_network_event_examples_are_valid`;
  - `test_nfr_com_03_every_consumed_event_example_is_valid` (v1, with its version);
  - `test_nfr_sec_08_v2_network_events_that_break_their_contract_are_rejected` (a stop without
    `travel_minutes`, a `null` latitude);
  - `test_nfr_com_08_network_version_notification_does_not_handle_is_rejected` (`event_version: enum [1, 2]`);
  - `test_nfr_com_08_network_events_keep_v2_without_their_v1_contracts`.

  Without version 2 in the network set, the v2 tests fail. (Refs: FR-NET-06, NFR-COM-03, NFR-COM-08,
  NFR-SEC-08, TD-001, TD-002)
- [x] 2.2 Add `test_fr_net_06_core_v2_network_events_reach_notification_worker` to
  `tests/integration/test_core_to_notification_events.py`:
  - core's `EventPublisher` publishes `core.line.updated` and `core.stop.updated` v2, and `core.stop.updated`
    v1;
  - one v2 stop event is published twice;
  - a v2 line event without `travel_minutes` goes to the exchange directly, before the last valid event.

  Verify, against RabbitMQ and PostgreSQL:
  - every valid event is in `processed_events`, the repeated one once;
  - `latest_changes` holds the line and the stop at the occurred_at of their newest event;
  - the broken event is not processed, and the queue is empty.

  (Refs: FR-NET-06, NFR-COM-06, NFR-TST-04, TD-001)

## 3. History endpoints

- [x] 3.1 `testsupport/notifications.insert_notification` takes a version. Add acceptance tests in
  `notification/tests/integration/test_notification_endpoints.py`:
  - `test_fr_not_06_read_v2_line_notification`: `event_version` 2, `travel_minutes` in the snapshot, and the
    response follows the contract;
  - `test_nfr_sec_01_other_passengers_v2_notification_returns_404`.

  Verify: both pass against PostgreSQL. (Refs: FR-NOT-06, NFR-COM-03, NFR-SEC-01, TD-003)

## 4. Documentation

- [x] 4.1 Update `docs/notification.md`: the versions the worker accepts per event type, the `event_version`
  field, and the v2 rows of the snapshot schema table. Verify: `grep` finds `line-v2` and `stop-v2` and the
  handled versions in the document. (Refs: NFR-MNT-03, TD-001, TD-003)

## 5. Integration checks

- [x] 5.1 Run the full validation as CI does. Verify: these exit 0:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF` set;
  - `openspec validate --all --strict`;
  - `docker compose --env-file .env.example config`.

  (Refs: NFR-CI-01, NFR-TST-02, NFR-TST-04)
- [x] 5.2 Write `openspec/changes/accept-network-events-v2/review.md`: one entry per claim with the command,
  exit code and a PASS or DEFERRED verdict. Mark DEFERRED, with follow-ups:
  - a real network event from core's relay (FEAT-CORE-07);
  - the merge of `main` after #93.

  Verify: `openspec validate accept-network-events-v2 --strict` exits 0. Changed while applying: #93 merged
  during apply, so the merge of `main` is PASS, not DEFERRED. (Refs: NFR-MNT-01, NFR-TST-09)

## 6. Review of `00ceb31`

- [x] 6.1 Address the two reviews of `00ceb31`: trace NFR-SEC-01 in the proposal and the history requirement's
  `Implements:`, and NFR-MNT-03 in the proposal; record the full SHA used for `EVENT_CONTRACT_BASE_REF` in 5.1;
  name #93's squash commit `e1c2837` in TD-004; assert the `duplicate` outcome in the integration test of 2.2;
  rename `NOTIFIED_EVENT_VERSION` to `BASE_EVENT_VERSION`; and record in the Migration Plan how the pull
  request was opened. Verify: the tests of 1.1 and 2.2 pass, the outcome assertion fails when a duplicate is
  reported as `accepted`, and the full validation of 5.1 passes. (Refs: NFR-SEC-01, NFR-MNT-03, NFR-COM-06,
  NFR-MNT-01)

## Workflow follow-up

- Branch `feat/accept-network-events-v2`. Commits `<type>(notification): ...`, each with the footer
  `Refs: <IDs>, accept-network-events-v2/<task>`.
- Push the branch. Open the pull request only after #93 merges and `main` is merged here. It asks the web
  owner (#60) to look at the contract, and the core owner to look at the versions notification accepts.
- Archive the change as the last commit of the PR when a human asks.
