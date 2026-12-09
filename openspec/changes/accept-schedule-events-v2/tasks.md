# Tasks

Assumptions recorded while planning (confirm in review):

- #98 (`add-schedules-and-trips`) merges with `schedule-summary-v2` and the two v2 schedule event contracts as
  they are on its branch at `5e9c416`. This branch merges #98's branch until then (TD-003).
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL` and a real
  RabbitMQ 4 with the Management API through `TEST_RABBITMQ_URL` and `RABBITMQ_MANAGEMENT_URL`.

## 1. History contract

- [x] 1.1 Add the `event_version` 2 branch for `core.schedule.published` and `.withdrawn`
  (`schedule-summary-v2`) to `Notification` in `contracts/openapi/notification-v1.yaml`, and update the
  `event_version` description. Name `schedule-summary-v2` in the notification line under Versioning in
  `contracts/README.md`. Verify: `python -m pytest -q tests/test_contracts.py -k notification` passes, and
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` fails when the worker handles version 2
  of the schedule events and the branch is missing, or when the branch points at `schedule-summary-v1`.
  (Refs: FR-NOT-06, NFR-COM-03, NFR-COM-08, TD-002)

## 2. Worker

- [x] 2.1 In `notification/events/contract.py`, add `SCHEDULE_EVENT_TYPES` and handle `(1, 2)` for them.
  Verify: `notification/tests/test_event_contract.py` passes with:
  - `test_nfr_com_03_consumed_event_types_and_queue_come_from_contracts` (versions `[1, 2]` for the eight
    network and schedule types);
  - `test_fr_net_06_v2_schedule_event_examples_are_valid`;
  - `test_nfr_sec_08_v2_schedule_event_that_breaks_its_contract_is_rejected` (`data: required line_id`);
  - `test_nfr_com_08_schedule_version_notification_does_not_handle_is_rejected` (`event_version: enum [1, 2]`);
  - `test_nfr_com_08_schedule_events_keep_v2_without_their_v1_contracts`.

  Without the schedule types in the handled set, the v2 tests fail. (Refs: FR-NET-06, NFR-COM-03, NFR-COM-08,
  NFR-SEC-08, TD-001)
- [x] 2.2 Add `test_fr_net_06_core_v2_schedule_events_reach_notification_worker` to
  `tests/integration/test_core_to_notification_events.py`:
  - core's `EventPublisher` publishes `core.schedule.withdrawn` v1 and `core.schedule.published` v2 of one
    schedule, the v2 one twice;
  - a v2 schedule event without `line_id` goes to the exchange directly, before a last valid v2 event.

  Verify, against RabbitMQ and PostgreSQL:
  - the outcomes are logged as `accepted`, `accepted`, `duplicate` and `accepted`;
  - every valid event is in `processed_events`, the repeated one once;
  - `latest_changes` holds each schedule at the `occurred_at` of its newest event;
  - the broken event is in the dead-letter queue, and the queue is empty.

  (Refs: FR-NET-06, NFR-COM-06, NFR-TST-04, TD-001)

## 3. History endpoints

- [x] 3.1 Add acceptance tests in `notification/tests/integration/test_notification_endpoints.py`:
  - `test_fr_not_06_read_v2_schedule_notification`: `event_version` 2, no `outdated` in the snapshot, and the
    response follows the contract;
  - `test_nfr_sec_01_other_passengers_v2_schedule_notification_returns_404`.

  Verify: both pass against PostgreSQL. (Refs: FR-NOT-06, NFR-COM-03, NFR-SEC-01, TD-002)

## 4. Documentation

- [x] 4.1 Update `docs/notification.md`: the versions the worker accepts per event type and the v2 schedule row
  of the snapshot schema table. Verify: `grep` finds `schedule-summary-v2` and the handled versions of the
  schedule events in the document. (Refs: NFR-MNT-03, TD-001, TD-002)

## 5. Integration checks

- [x] 5.1 Run the full validation as CI does. Verify: these exit 0:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, its full SHA recorded;
  - `openspec validate --all --strict`;
  - `docker compose --env-file .env.example config`.

  (Refs: NFR-CI-01, NFR-TST-02, NFR-TST-04)
- [x] 5.2 Write `openspec/changes/accept-schedule-events-v2/review.md`: one entry per claim with the command,
  exit code and a PASS or DEFERRED verdict. Mark DEFERRED, with follow-ups:
  - a real schedule event from core's relay (FEAT-CORE-07, #54);
  - the merge of `main` after #98.

  Verify: `openspec validate accept-schedule-events-v2 --strict` exits 0. (Refs: NFR-MNT-01, NFR-TST-09)

## 6. Review of `5856daf`

- [x] 6.1 Address the two reviews of `5856daf`: rewrap the 175-character line in `docs/notification.md`; fix
  its outdated "leaves the bindings to core", which #114 changed, instead of opening an issue; rename the
  integration helper `network_event` to `written_by_core`; say in the proposal that NFR-MNT-03 is carried by
  task 4.1, and that the contract check is #106's existing test in `tests/test_contracts.py`. Verify: ruff,
  `openspec validate --all --strict`, the notification and contract tests, and
  `tests/integration/test_core_to_notification_events.py` pass. (Refs: NFR-MNT-03, NFR-TST-04, NFR-MNT-01)

## 7. Merge of `main` after #98

- [x] 7.1 After #98 merges, merge `main` here. Keep `main`'s `core/`, which is #98's approved head, and drop
  the unarchived `add-schedules-and-trips` folder of #98's branch. Verify: `core/` has no diff against `main`,
  and the diff against `main` is the files of this change only. (Refs: NFR-MNT-01)
- [x] 7.2 Since #122, core's outbox dispatcher exists. Add
  `test_fr_net_06_core_schedule_events_reach_notification_through_dispatcher` to
  `tests/integration/test_core_to_notification_events.py`: core's API creates, publishes and withdraws a
  schedule, the dispatcher publishes what core wrote to its outbox, and the worker consumes it. Verify, against
  RabbitMQ and PostgreSQL: core wrote both schedule events at version 2; every event bound to notification is
  `accepted` once; `latest_changes` holds the schedule at its withdrawal; no queue keeps a message. Without
  version 2 of the schedule events in the handled set, the test fails. (Refs: FR-NET-06, NFR-COM-08,
  NFR-TST-04)
- [x] 7.3 Run the full validation of 5.1 again at the merged head, with the broker definitions of `main`
  loaded, and record it in `review.md`, closing both DEFERRED claims of 5.2. Verify: the commands of 5.1 exit
  0 with `EVENT_CONTRACT_BASE_REF` at the merged `main`, and `openspec validate accept-schedule-events-v2
  --strict` exits 0. (Refs: NFR-CI-01, NFR-TST-02, NFR-TST-04, NFR-MNT-01)

## Workflow follow-up

- Branch `feat/accept-schedule-events-v2`. Commits `<type>(notification): ...`, each with the footer
  `Refs: <IDs>, accept-schedule-events-v2/<task>`.
- Push the branch and open the pull request against `main`, stacked on #98. It asks the core owner to look at
  the versions notification accepts, and the web owner to look at the contract.
- Archive the change as the last commit of the PR, after #98 merges, when a human asks.
