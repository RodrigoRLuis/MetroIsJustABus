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

Section 7 ran on 2026-12-08 and 2026-12-09 in a separate git worktree of the branch, with the same venv and
containers, after #122 and #98 had squash-merged and #121 followed. The definitions of `main` (with #122's retry
queues and `notification-retry` policy) were loaded again before the runs.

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
  - Verdict when written: DEFERRED. The relay did not exist yet. Follow-up: FEAT-CORE-07 (#54). The
    integration test of 2.2 uses core's `EventPublisher`, as the relay will.
  - Closed in 7.2: #122 added core's outbox dispatcher, and the new test passes (PASS).
- Claim: the branch works with `main` after #98 merges.
  - Verdict when written: DEFERRED. #98 was open. Follow-up: after #98 merges, merge `main` here, run the full
    validation again and record it in this file before the archive.
  - Closed in 7.1 and 7.3 (PASS).

### Drift found while applying

- `docs/notification.md` (Event worker) says the worker "leaves the bindings to core". Since #114 the bindings
  come from `infra/rabbitmq/definitions.json`, and core no longer declares them. This is not part of this
  change, so it is reported to the notification owner, not fixed here. Changed after review: both reviews asked
  for an issue, and the notification owner chose to fix it in this pull request instead (6.1).
- Found in 7.2: `design.md` (Context, Goals, the risk "Core's relay publishes before this change is deployed"
  and Migration step 2) and `proposal.md` (Why) describe core's relay as future work. Since #122 it exists, and
  since #98 core writes its schedule events at version 2, so the risk is live on `main`: until this change
  merges, notification rejects every schedule event that core publishes, and the broker dead-letters it. The
  design text records the reasoning at planning time and is left as it is; reported here. Changed after the
  review of `33171c3`: the notification owner asked for a note, so `design.md` (Context) now has an "Update
  after #122" entry. It also says that `docs/broker-topology.md` documents no way to move dead-lettered
  messages back, which the risk's mitigation assumes.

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

### 7.1 Merge of `main` after #98

- Claim: `main` is merged here after #98, and the branch adds only this change's files to it. Merges:
  `3a3b46e` (`main` at `5b1cae7`, #98) and `659be0c` (`main` at `71260e1`, #121, no conflict).
- Conflicts and how they were resolved:
  - eight files under `core/` conflicted only because #98 was squash-merged after commits that came after
    `5e9c416`. `main`'s `core/` is #98's approved head (`9555065`, no diff), so it was taken as it is;
  - git kept the unarchived `openspec/changes/add-schedules-and-trips/` of #98's branch next to `main`'s
    archived copy. It was removed;
  - `docs/notification.md`: this branch's sentence on the definitions is kept, and it now names #122's retry
    policy as well (`notification-retry` is in `infra/rabbitmq/definitions.json`);
  - `tests/integration/test_core_to_notification_events.py`: the v2 schedule test and #122's delivery chain
    tests are both kept, with both sets of imports.
- Commands, at `659be0c`:
  - `git diff --stat origin/main -- core/`: no output;
  - the names of `git diff origin/main` compared with those of `git diff bc2f444 5ac3ad4`: the same 13 files;
  - for the 11 files without a conflict, the changed lines of both diffs compared: identical;
  - `git diff --stat 5e9c416 origin/main -- contracts/events/`: no output, so the assumption at the top of
    `tasks.md` holds: #98 merged the v2 schedule event contracts as they were at `5e9c416`.
- Exit code: 0 for every command above
- Verdict: PASS

### 7.2 Core's own schedule events through the outbox dispatcher

- Claim: core's API creates, publishes and withdraws a schedule; #122's dispatcher publishes what core wrote to
  its outbox; the worker accepts each of the 15 events bound to notification once (two `core.stop.created`,
  `core.line.created`, `core.schedule.published` and `.withdrawn`, both at version 2, and ten
  `core.trip.withdrawn`). `latest_changes` holds the schedule at its withdrawal, and every notification queue
  is empty, so nothing was dead-lettered.
- Command: `CI=true python -m pytest -q tests/integration/test_core_to_notification_events.py` against RabbitMQ
  and PostgreSQL (7 passed), including
  `test_fr_net_06_core_schedule_events_reach_notification_through_dispatcher` (`c46a54f`).
- Rework: the first run failed at the outcome assertion with no outcomes at all. `create_app` configures the
  process's logging and clears the root handlers, `caplog`'s included. In `c46a54f` the test added the handler
  back after creating the app; the code under test is unchanged.
- Rework after the review of `33171c3`: the handler added back stayed on the root logger after the test, and
  pytest's own handlers were gone (checked with a throwaway test that lists the root handlers after it). The
  test now replaces `platform_common.runtime.configure_logging` with `monkeypatch` while it creates the app, so
  `caplog` is never removed and monkeypatch restores the function. Checked again with the throwaway test: the
  root handlers after the test are the same as when the module is only imported. The JSON `StreamHandler`
  among them comes from `core/app.py`'s module-level `create_app()` at import, not from the test. Then
  `CI=true python -m pytest -q tests/integration/test_core_to_notification_events.py`: 7 passed, and the
  mutation below fails as before (1 failed).
- Independent check (mutation): with `notification/events/contract.py` taken from `main` (schedule events at
  version 1 only), the test failed at the outcome assertion: both schedule events were missing from the
  accepted ones. Restored, and `git diff HEAD -- notification/events/contract.py` is empty.
- Exit code: 0
- Verdict: PASS

### 7.3 Full validation after the merge

- Claim: the merged branch passes the checks CI runs.
- Commands, at `659be0c`, with `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`
  (`71260e1b980caa70c85c376684db82d5f704c500`):
  - `sh infra/rabbitmq/load-definitions.sh`: definitions loaded;
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: all checks
    passed;
  - `openspec validate --all --strict`: 11 passed (one fewer than in 5.1, because #98 archived its change);
  - `openspec validate accept-schedule-events-v2 --strict`: valid;
  - `docker compose --env-file .env.example config`: passed;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 1163 passed, 1
    skipped in 1896.83 s. Line coverage: `notification/events/contract.py` 100%.
- The test of 7.2 came after this run, at `c46a54f`; 7.2 records its own run, and CI runs the full suite on the
  pushed head.
- Observed, not caused by this change: an earlier full run, at `3a3b46e` (`EVENT_CONTRACT_BASE_REF`
  `5b1cae7a14f5aa2c45a2b2874b6ac3e8c76db491`), had 1 failure, 1162 passed and 1 skipped in 318.51 s.
  `core/tests/integration/test_event_routing.py::test_nfr_com_05_retry_without_expiration_returns_within_ceiling`
  (#122) received another event than the one it published. Run alone right after, the file failed twice, then
  passed three times in a row, and the test passed in the run above. This change touches no file under `core/`
  (7.1), and `main`'s CI passed. Cause not found, and not fixed here. Follow-up: #128, for #122's owner.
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
| 7.1 Merge of `main` after #98 | PASS |
| 7.2 Core's own schedule events through the outbox dispatcher | PASS |
| 7.3 Full validation after the merge | PASS |
| Event from core's outbox relay (5.2) | PASS, closed in 7.2 (was DEFERRED, #54) |
| Merge of `main` after #98 (5.2) | PASS, closed in 7.1 and 7.3 (was DEFERRED) |
