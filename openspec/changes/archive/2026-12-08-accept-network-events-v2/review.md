# Review: accept-network-events-v2

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-08): macOS, Python 3.11.15 in the venv used for the earlier notification changes
(core, notification and ticketing requirements, `pytest-cov` and `typeguard`, as the CI backend job installs).
Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against `postgres:17-alpine` on
`127.0.0.1:55432` and `rabbitmq:4-management-alpine` on `127.0.0.1:55672` (Management API on `55673`), started
by hand as in `add-core-event-consumer` because of the Erlang cookie under OrbStack. The notification owner
(JSimoes04) chose the scope before planning: a new change stacked on #86's branch with #93's branch merged, and
both versions of the network events. The branch starts from `feat/add-core-event-consumer` at `88898f2` and
merges #93's branch at `de17f8f` (`3ae2d80`).

## Evidence

### 1.1 History contract

- Claim: `Notification` in `contracts/openapi/notification-v1.yaml` has `event_version` 2 branches for
  `core.line.updated` and `.deactivated` (snapshot `line-v2`) and `core.stop.updated` and `.deactivated`
  (snapshot `stop-v2`). The v1 branches are unchanged, the list example starts with a v2 line notification, and
  `contracts/README.md` names `line-v1`, `line-v2`, `stop-v1` and `stop-v2`. The contract test pairs every
  branch with the change type and version it covers, and checks that the pairs are exactly the ones the worker
  handles, with versions 1 and 2.
- Command: `python -m pytest -q tests/test_contracts.py -k notification` (34 passed, 184 deselected), with
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` and
  `test_nfr_com_03_notification_example_snapshots_match_core_schemas`.
- Independent check (mutation): with the v2 line branch pointing at `line-v1`,
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` failed with
  `AssertionError: ('core.line.updated', 2)` (1 failed, 46 passed, with the history endpoint tests in the same
  run); restored. The example test and the history tests kept passing: `line-v1` allows fields it does not
  define, so a v2 snapshot also follows it. The task said both tests fail; its text now says which one does.
- Exit code: 0
- Verdict: PASS

### 2.1 Worker

- Claim: `notification/events/contract.py` handles versions 1 and 2 of the six network event types and version
  1 of the others (`HANDLED_EVENT_VERSIONS`). Validators are keyed by type and version, the event's
  `event_version` picks the contract, and an unhandled version is rejected with `event_version: const 1` or
  `event_version: enum [1, 2]`. A missing or non-integer version is checked against the newest contract, so the
  reason names the envelope rule. `Event` carries `event_version`. The 7.1 tests of `add-core-event-consumer`
  use `core.trip.updated`.
- Command: `python -m pytest -q notification/tests/test_event_contract.py
  notification/tests/test_event_service.py` (89 passed), including
  `test_fr_net_06_v2_network_event_examples_are_valid` (six types),
  `test_nfr_com_03_every_consumed_event_example_is_valid`,
  `test_nfr_sec_08_v2_network_events_that_break_their_contract_are_rejected` (`data/stops/1: required
  travel_minutes`, `data/latitude: type number`),
  `test_nfr_com_08_network_version_notification_does_not_handle_is_rejected` (versions 0, 3 and 99),
  `test_nfr_sec_08_network_event_without_an_integer_version_is_rejected` and
  `test_nfr_com_08_network_events_keep_v2_without_their_v1_contracts`.
- Independent check (mutation): with the network types handling only `(1,)`, 15 tests failed in
  `notification/tests/test_event_contract.py`, `tests/test_contracts.py` and
  `tests/integration/test_core_to_notification_events.py` (284 passed): the consumed-types test, the six v2
  example tests, both broken-contract tests, the three unhandled-version tests, the v2-without-v1 test, the
  snapshot schema contract test and the integration test of 2.2. Restored.
- Exit code: 0
- Verdict: PASS

### 2.2 Core's v2 network events reach the worker

- Claim: through core's `EventPublisher` and real routing, a v1 and a v2 `core.stop.updated` (the v2 one
  twice) and a v2 `core.line.updated` are processed once each. `latest_changes` holds the stop at its v2
  event's `occurred_at` and the line at its own. A v2 line event without `travel_minutes`, sent to the exchange
  directly before the last valid event, is not processed and ends in `notification.core-events.v1.dlq`. The
  queue is empty afterwards.
- Command: `python -m pytest -q tests/integration/test_core_to_notification_events.py` against PostgreSQL 17 and
  RabbitMQ 4 with Management (2 passed), run twice in a row.
- Found while applying: the dead-letter assertion first saw 2 messages on a second run. The test's `reset`
  deleted the primary queues but not their `.retry` and `.dlq` queues, so the message from the earlier run was
  still there. `reset` now deletes all three per consumer, and two runs in a row pass.
- Independent check: the mutation of 2.1 made this test fail (the v2 events were not processed).
- Exit code: 0
- Verdict: PASS

### 3.1 History endpoints

- Claim: a stored v2 line notification is returned with `event_version` 2 and each stop's `travel_minutes`, in
  the single read and in the list, and both responses follow the contract. Another passenger's v2 stop
  notification answers `404 NOTIFICATION_NOT_FOUND` with the same message as an unknown id.
  `testsupport/notifications.insert_notification` takes the version.
- Command: `python -m pytest -q notification/tests/integration/test_notification_endpoints.py` against
  PostgreSQL 17 (13 passed); `-k v2` runs `test_fr_not_06_read_v2_line_notification` and
  `test_nfr_sec_01_other_passengers_v2_notification_returns_404` (2 passed, 11 deselected).
- Note: the contract check in the read test also passes against `line-v1` (see 1.1). The test of 1.1 guards the
  v2 branch.
- Exit code: 0
- Verdict: PASS

### 4.1 Documentation

- Claim: `docs/notification.md` names the versions the worker handles per event type and the rejection
  reasons, describes `event_version` as 1 or 2 for line and stop notifications, and has the v2 rows of the
  snapshot schema table.
- Command: `grep -c -E "line-v2|stop-v2|HANDLED_EVENT_VERSIONS" docs/notification.md` (3 lines).
- Exit code: 0
- Verdict: PASS

### 5.1 Full validation

- Claim: the branch passes CI's checks after `main` with #93 was merged in (through #86's branch, at `d4e0457`;
  only planning artifacts changed after that).
- Command:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA
    `e1c2837fe9043c7ca03592e2c62c3a81fe6315e3`, against PostgreSQL 17 and RabbitMQ 4 with Management: 961
    passed, 1 skipped (287 integration), exit 0. Line coverage: `notification/events/contract.py` 100%;
  - `openspec validate --all --strict`: 11 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- Exit code: 0 for every command above
- Verdict: PASS

### 5.2 Merge of `main` after #93

- Claim: #93 merged on 2026-12-08 (`e1c2837`) with the contracts this branch was built on, and `main` is merged
  here.
- Command: `git diff --stat de17f8f origin/main -- contracts/ core/ shared/ openspec/` (empty), then the merge
  of `feat/add-core-event-consumer` at `f5194c3`, which holds `main` (`d4e0457`, no file changed), and
  `git merge-base --is-ancestor origin/main HEAD`.
- Note: #93 merged without archiving `add-network-management`, so `main` keeps that change open and there was
  no folder to remove (TD-004 updated).
- Exit code: 0
- Verdict: PASS. Planned as DEFERRED; #93 merged during apply.

### 6.1 Review of `00ceb31`

- Claim: the points of the two reviews of `00ceb31` are addressed:
  - NFR-SEC-01 is traced: it is in the proposal's `Requirements:` line and in the `Implements:` of "Serve
    version 2 line and stop snapshots in the history", which has the other-passenger scenario. NFR-MNT-03, which
    task 4.1 cites, is in the proposal too;
  - 5.1 records `EVENT_CONTRACT_BASE_REF` as the full SHA it was run with. The compatibility gate accepts only a
    full SHA;
  - TD-004 says #93 was squash-merged as `e1c2837`, whose tree is identical to `de17f8f`
    (`git diff --stat de17f8f e1c2837` is empty);
  - the integration test of 2.2 asserts each event's outcome from the worker's log, so the second delivery of
    the v2 stop change is checked as `duplicate`, as the spec scenario says;
  - `NOTIFIED_EVENT_VERSION` in `tests/test_contracts.py` is now `BASE_EVENT_VERSION`, the version every event
    type routed to notification has;
  - step 1 of the Migration Plan records how the pull request was opened.
- Command: `python -m pytest -q tests/integration/test_core_to_notification_events.py` against PostgreSQL 17
  and RabbitMQ 4 with Management (2 passed), `python -m pytest -q tests/test_contracts.py -k notification`
  (34 passed, 184 deselected), `openspec validate accept-network-events-v2 --strict`, then the full validation
  of 5.1 again: ruff exit 0; `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing
  --cov=notification` with `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)` (`e1c2837…`): 961 passed,
  1 skipped, exit 0; `openspec validate --all --strict`: 11 passed; `docker compose --env-file .env.example
  config`: exit 0.
- Independent check (mutation): with `EventService` returning `accepted` for an event already in
  `processed_events`, only the new outcome assertion failed (`... : accepted` instead of `... : duplicate`);
  `processed_events` and `latest_changes` were still right. Restored.
- Exit code: 0 for every command above
- Verdict: PASS

### Merges of `main` after #81, #84 and #86, before the archive (2026-12-08)

- Claim: `main` with #81, #84 and #86 is merged here, and the change still passes every check. `main` now has
  the `notifications` spec and the requirement this change modifies, so the change can be archived.
- `main` was merged here three more times, without a rebase:
  - with GitHub's "Update branch" (`ae73a45`), after #109: no conflict;
  - after #81 merged (`49b0afb`): no file conflicted. This branch and `main` had two merge bases, which GitHub
    reported as a conflict, and the merge leaves `main` as the only one;
  - after #84 and #86 merged (`ce3bdcc`): one conflict in `docs/notification.md`. #86 had added a note that the
    worker rejects v2 network events until this change. This change makes the worker accept them, so its own
    text is kept and the note is dropped. `docs/notification.md` is the same as before the merge.
- Command: `openspec validate accept-network-events-v2 --strict` (valid, with no INFO about the missing
  `notifications` spec), then the full validation of 5.1 at `ce3bdcc`, against PostgreSQL 17 and RabbitMQ 4
  with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA
    `563f71aec8f8f116866efb82972b9ff807983733`: 1001 passed, 1 skipped (301 integration), exit 0. Line
    coverage: `notification/events/contract.py` 100%;
  - `openspec validate --all --strict`: 11 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- Before the archive, these match what was delivered, and no drift was found:
  - `requirements.md` (the IDs in the proposal);
  - `contracts/openapi/notification-v1.yaml` (the v2 line and stop branches) and `contracts/README.md`;
  - `docs/notification.md` (the versions the worker handles and the v2 rows of the snapshot table).
- The planning assumption that #81, #84 and #86 merge first is confirmed in `tasks.md`, and TD-004 records it.
- Found while archiving: in `openspec/specs/notifications/spec.md`, the modified requirement "Reject malformed
  events without blocking the queue" had 558 characters with its `Implements:` line, and
  `openspec validate --all --strict` refuses requirement text over 500. Validating the change alone does not
  check this. The delta now says the same in 490 with that line: the envelope, an event type routed to notification, an
  `event_version` it handles for that type, and that version's data schema, ignoring undefined fields.
- Exit code: 0 for every command above
- Verdict: PASS

### Deferred claims

| Claim | Why deferred | Follow-up |
|---|---|---|
| A network event that core's outbox relay publishes reaches the worker | Nothing relays core's outbox yet; 2.2 publishes with core's `EventPublisher`, as the relay will | FEAT-CORE-07 (#54) |

## Summary

| Task | Verdict |
|---|---|
| 1.1 History contract | PASS |
| 2.1 Worker | PASS |
| 2.2 Core's v2 network events reach the worker | PASS |
| 3.1 History endpoints | PASS |
| 4.1 Documentation | PASS |
| 5.1 Full validation | PASS |
| 5.2 Review, merge of `main` after #93 | PASS |
| 6.1 Review of `00ceb31` | PASS |
| Merges of `main` after #81, #84 and #86 | PASS |
| Event from core's outbox relay | DEFERRED (#54) |
