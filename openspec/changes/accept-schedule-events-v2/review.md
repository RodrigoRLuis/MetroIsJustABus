# Review: accept-schedule-events-v2

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-08): macOS, Python 3.11.15 in the venv used for the earlier notification changes
(core, notification and ticketing requirements, `pytest-cov` and `typeguard`, as the CI backend job installs).
Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against `postgres:17-alpine` on
`127.0.0.1:55432` and `rabbitmq:4-management-alpine` on `127.0.0.1:55672` (Management API on `55673`), started
by hand as in `add-core-event-consumer`. Since #114, the broker topology comes from
`infra/rabbitmq/definitions.json`, so it was loaded with `sh infra/rabbitmq/load-definitions.sh`, as the CI step
does. The core owner asked on 2026-12-08 for this change, to merge together with #98, and the notification owner
(JSimoes04) chose to do it before the matching work. The branch starts from `main` at `e42ba93` and merges #98's
branch at `5e9c416` (`bc2f444`).

## Evidence

### 1.1 History contract

- Claim: `Notification` in `contracts/openapi/notification-v1.yaml` has an `event_version` 2 branch for
  `core.schedule.published` and `.withdrawn` with a `schedule-summary-v2` snapshot. The v1 branch is unchanged,
  the `event_version` description names the schedule notifications, and `contracts/README.md` names
  `schedule-summary-v2` among the snapshots notification serves.
- Command: `python -m pytest -q tests/test_contracts.py -k notification` (34 passed, 203 deselected), with
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts`; then `python -m pytest -q
  tests/test_contracts.py` (237 passed).
- Independent checks (mutation), with the worker of 2.1 in place:
  - without the v2 branch, the snapshot schema test failed at `assert sorted(mapped) == sorted(handled)` (1
    failed, 33 passed);
  - with the v2 branch pointing at `schedule-summary-v1`, the same test failed (1 failed, 33 passed).
- Note: the contract test requires one branch per pair the worker handles, so it passes only with the worker
  change of 2.1. Commit `ffc1ffb` alone fails it; `62586e1` makes it pass.
- Exit code: 0
- Verdict: PASS

### 2.1 Worker

- Claim: `notification/events/contract.py` adds `SCHEDULE_EVENT_TYPES` and handles versions 1 and 2 of
  `core.schedule.published` and `.withdrawn`, next to the six network types. Any other version is rejected with
  `event_version: enum [1, 2]`. The v1-removal test helper is shared by the network and schedule tests.
- Command: `python -m pytest -q notification/tests/test_event_contract.py` (86 passed), including
  `test_nfr_com_03_consumed_event_types_and_queue_come_from_contracts` (versions `[1, 2]` for the eight network
  and schedule types), `test_fr_net_06_v2_schedule_event_examples_are_valid` (both types),
  `test_nfr_sec_08_v2_schedule_event_that_breaks_its_contract_is_rejected` (`data: required line_id`),
  `test_nfr_com_08_schedule_version_notification_does_not_handle_is_rejected` (versions 0, 3 and 99) and
  `test_nfr_com_08_schedule_events_keep_v2_without_their_v1_contracts`.
- Independent check (mutation): with only the network types handling `(1, 2)`, 8 tests failed (78 passed): the
  consumed-types test, both v2 example tests, the broken-contract test, the three unhandled-version tests and the
  v2-without-v1 test. Restored.
- Exit code: 0
- Verdict: PASS

### 2.2 Core's v2 schedule events reach the worker

- Claim: core's `EventPublisher` publishes `core.schedule.withdrawn` v1 and `core.schedule.published` v2 of one
  schedule, the v2 one twice, and a v2 event of another schedule. A v2 event without `line_id` goes to the
  exchange directly before the last one. The worker logs `accepted`, `accepted`, `duplicate` and `accepted`;
  `processed_events` holds the three valid events once each; `latest_changes` holds each schedule at the
  `occurred_at` of its newest event; the broken event is in `notification.core-events.v1.dlq`, and the queue is
  empty.
- Command: `CI=true python -m pytest -q tests/integration/test_core_to_notification_events.py` against RabbitMQ
  and PostgreSQL (3 passed), including `test_fr_net_06_core_v2_schedule_events_reach_notification_worker`.
- Independent check (mutation): with only the network types handling `(1, 2)`, the test failed at the outcome
  assertion: only the v1 event was accepted. Restored.
- Exit code: 0
- Verdict: PASS

### 3.1 History endpoints

- Claim: a notification stored from a `core.schedule.published` event with `event_version` 2 is returned with
  version 2 and its snapshot without `outdated`, alone in the list, and both responses follow
  `notification-v1.yaml`. Another passenger's v2 schedule notification answers `404 NOTIFICATION_NOT_FOUND`,
  with the same message as an unknown id.
- Command: `CI=true python -m pytest -q notification/tests/integration/test_notification_endpoints.py -k v2`
  against PostgreSQL (4 passed, 11 deselected), including `test_fr_not_06_read_v2_schedule_notification` and
  `test_nfr_sec_01_other_passengers_v2_schedule_notification_returns_404`.
- Independent check (mutation): with the v2 schedule branch pointing at `schedule-summary-v1`,
  `test_fr_not_06_read_v2_schedule_notification` failed (1 failed, 1 passed). Restored.
- Exit code: 0
- Verdict: PASS

### 4.1 Documentation

- Claim: `docs/notification.md` lists versions 1 and 2 of the two schedule events among the versions the worker
  handles, says that schedule notifications have version 1 or 2, and has the v2 schedule row of the snapshot
  schema table.
- Command: `grep -n "schedule-summary-v2\|two schedule events" docs/notification.md` (lines 93 and 120).
- Exit code: 0
- Verdict: PASS

### 5.1 Full validation

- Claim: the branch passes the checks CI runs.
- Commands, at `270d033`:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: all checks
    passed;
  - `openspec validate --all --strict`: 12 passed;
  - `docker compose --env-file .env.example config`: passed;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)` (`e42ba939fe16b3d0a9358b08aee5dc7f3dec2189`): 1120
    passed, 1 skipped (379 integration) in 308.67 s. Line coverage: `notification/events/contract.py` 100%.
- Exit code: 0 for every command above
- Verdict: PASS

### 5.2 Deferred claims

- Claim: a schedule event published by core's outbox relay reaches the worker.
  - Verdict: DEFERRED. The relay does not exist yet. Follow-up: FEAT-CORE-07 (#54). The integration test of 2.2
    uses core's `EventPublisher`, as the relay will.
- Claim: the branch works with `main` after #98 merges.
  - Verdict: DEFERRED. #98 is open. Follow-up: after #98 merges, merge `main` here, run the full validation
    again and record it in this file before the archive.

### Drift found while applying

- `docs/notification.md` (Event worker) says the worker "leaves the bindings to core". Since #114 the bindings
  come from `infra/rabbitmq/definitions.json`, and core no longer declares them. This is not part of this
  change, so it is reported to the notification owner, not fixed here. Changed after review: both reviews asked
  for an issue, and the notification owner chose to fix it in this pull request instead (6.1).

### 6.1 Review of `5856daf`

- Claim: the follow-ups of the two reviews of `5856daf` are done. `docs/notification.md` says that the broker's
  definitions bind the queue and set the `notification-dead-letter` policy (checked against
  `infra/rabbitmq/definitions.json`: the queue has no arguments, 19 bindings, and the policy), and the
  validation step is rewrapped (`5981992`). The integration helper is `written_by_core`, with the correlation id
  `core-written-event` (`afe2d3c`). The proposal says that task 4.1 carries NFR-MNT-03, and that the contract
  check is #106's existing test.
- Commands:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: all checks
    passed;
  - `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main) python -m pytest -q -m "not integration"
    notification/tests tests/test_contracts.py` (`e42ba939fe16b3d0a9358b08aee5dc7f3dec2189`): 464 passed, 82
    deselected;
  - `CI=true python -m pytest -q tests/integration/test_core_to_notification_events.py` against RabbitMQ and
    PostgreSQL, with the definitions loaded: 3 passed;
  - `openspec validate --all --strict`: 12 passed.
- The full validation of 5.1 runs again after #98 merges and `main` is merged here (5.2).
- Exit code: 0 for every command above
- Verdict: PASS

## Summary

| Task | Verdict |
|---|---|
| 1.1 History contract | PASS |
| 2.1 Worker | PASS |
| 2.2 Core's v2 schedule events reach the worker | PASS |
| 3.1 History endpoints | PASS |
| 4.1 Documentation | PASS |
| 5.1 Full validation | PASS |
| 6.1 Review of `5856daf` | PASS |
| Event from core's outbox relay | DEFERRED (#54) |
| Merge of `main` after #98 | DEFERRED (after #98 merges) |
