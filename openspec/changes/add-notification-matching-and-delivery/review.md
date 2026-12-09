# Review: add-notification-matching-and-delivery

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-08 and 2026-12-09): macOS, Python 3.11.15 in the venv used for the earlier
notification changes. Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against
`postgres:17-alpine` and `rabbitmq:4-management-alpine` started by hand, with the broker's definitions loaded by
`infra/rabbitmq/load-definitions.sh`: on ports 55432 and 55672 for 1.1 to 5.1, then on a private pair (56432 and
56672) for 6.1, because another session ran its own tests against the first pair at the same time. The branch
starts from #86's branch, merges `main` after #81, #84, #86 and #106 merged (`3d4ad5b`), and merges `main`
again after #98, #121 and #122 (`c9cd7de`).

## Evidence

### 1.1 Decision

- Claim: The core owner (dragondann) approved ADR-010 on #43 on 2026-12-08
  ([comment](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/43#issuecomment-7529235193)): match only on
  what core's events carry, with no local copy and no contract change. The comment confirms both assumptions of
  `tasks.md`. Every trip event with `cause_disruption_id` X is about a trip in X's `trip_ids`, which only grow
  (TD-006 of `add-disruption-management`). `core.trip.updated` is written only for a capacity override. It also
  asks to record the line-edit limit (TD-008 of `add-schedules-and-trips`) and to read a reinstated trip's
  `status`. These are the answers the core owner first sent by private message, which ADR-010, TD-001 to TD-003
  and the spec follow since `8998312`. `docs/adr/010-matching-from-event-relations.md` now says Accepted, and
  the design no longer lists the missing approval as a risk.
- Command: `gh issue view 43 --json comments --jq '.comments[] | select(.author.login == "dragondann") |
  [.createdAt, .url] | @tsv'` (one comment, `2026-12-08T19:51:15Z`, the URL above);
  `grep -n '^- Status' docs/adr/010-matching-from-event-relations.md` (`3:- Status: Accepted`);
  `openspec validate add-notification-matching-and-delivery --strict` (`Change ... is valid`).
- Exit code: 0
- Verdict: PASS

### 1.2 Project context

- Claim: `openspec/config.yaml` no longer lists indirect matching under the open decisions. A new matching
  decision names ADR-010 and keeps the sentence that notification needs no passenger contact data (ADR-007), as
  #91 did for the payment step and ADR-009. The notification owner asked for it on 2026-12-08, after the
  approval of 1.1.
- Command: `grep -n 'ADR-010' openspec/config.yaml` (line 71, under `# Matching decision`);
  `grep -n -i 'indirect' openspec/config.yaml` (exit 1: no match); `openspec validate --all --strict`
  (11 passed). No test reads `config.yaml` (`grep` over the test folders finds none).
- Exit code: 0 for the first and last commands; 1 for the second, as expected
- Verdict: PASS

### 2.1 Matching rules

- Claim: `notification/events/matching.py` holds `targets_of(event)` and `interest_of(event)`, pure functions
  with no SQL and no broker. Targets follow TD-001: a trip names itself, its line, every stop and every
  alternative stop; a disruption its `line_ids`, `stop_ids` and `trip_ids`; a schedule its line; a line update
  or deactivation the line and its stops; a stop update or deactivation the stop. Each target appears once. A
  trip event with `cause_disruption_id` has no targets and no event type (TD-002). Event types follow TD-003:
  `core.trip.updated`, `core.account.deleted`, `core.line.created` and `core.stop.created` map to none, a
  disruption maps by its `type`, and `core.trip.reinstated` maps by the snapshot's `status`.
- Command: `python -m pytest -q notification/tests/test_matching.py` (47 passed), with the seven tests the task
  names. Two tests were added while applying: `test_fr_not_01_alternative_stop_on_the_route_is_targeted_once`
  (in the contract's example, the alternative stop is another stop of the same trip) and
  `test_fr_not_01_every_contract_example_targets_lines_stops_or_trips`, which runs every example notification
  handles, at versions 1 and 2, with and without a cause, for the task's check that examples give only line,
  stop and trip targets. `python -m ruff check` on both files passed.
- Independent check (mutation, NFR-TST-09): each change below was made to `matching.py`, the test file was run
  and the file was restored (`diff` clean afterwards).
  - Alternative stops dropped: `test_fr_not_01_diverted_trip_targets_alternative_stop` failed (1 failed).
  - `core.trip.reinstated` always `cancellation`: the per-type and the reinstated tests failed (2 failed).
  - The cause check removed from `targets_of`: the six cases of
    `test_fr_not_03_trip_event_caused_by_disruption_targets_nothing` failed.
  - A disruption's `trip_ids` dropped: the four cases of `test_fr_not_01_disruption_targets_expanded_scope`
    failed.
  - A line's stops dropped: both versions of `test_fr_not_01_schedule_line_and_stop_targets` failed.
  - `core.trip.updated` mapped to `schedule_change`: `test_fr_sub_03_event_type_of_interest_per_core_event`
    failed.
  - Targets not deduplicated: the alternative-stop test and the diverted example failed (2 failed).
- Exit code: 0
- Verdict: PASS

### 3.1 Delivery

- Claim: `EventService.handle` calls `deliver` after a change is accepted, in the same transaction, only when
  the change has an event type of interest and at least one target. `Result` carries the count, and
  `describe()` gives `accepted, <n> notifications` (`1 notification` for one). `EventRepository.deliver` runs
  the statement of TD-004 and returns its row count. Duplicate and stale changes never reach it. The text
  parameters are cast to `text` because psycopg sends Python strings untyped; the design's statement now shows
  the casts. Its sentence that the worker accepts only version 1 was out of date since #106 and now says the
  contract has a branch for every handled version.
- Command: `python -m pytest -q notification/tests/test_event_service.py` (13 passed), with
  `test_fr_not_02_accepted_change_is_delivered_with_its_targets`,
  `test_fr_not_03_duplicate_or_stale_change_delivers_nothing` and
  `test_fr_not_01_change_without_interest_or_targets_delivers_nothing`. `test_fr_not_05_fresh_change_is_accepted`
  now checks the outcome only, and the two worker integration tests that read the log expect
  `accepted, 0 notifications`. With PostgreSQL 17 and RabbitMQ 4 started by hand,
  `CI=true python -m pytest -q notification/tests` gave 350 passed. `python -m ruff check notification` passed.
- Independent check (mutation): without the guard on event type and targets,
  `test_fr_not_01_change_without_interest_or_targets_delivers_nothing` failed; with `deliver` never called,
  `test_fr_not_02_accepted_change_is_delivered_with_its_targets` failed (1 failed each); restored, 13 passed.
  The statement itself is checked against a real database in 3.2.
- Exit code: 0
- Verdict: PASS

### 3.2 Acceptance against a real database

- Claim: against a migrated PostgreSQL 17 and through the application role `notification_app`, a change reaches
  the subscribers of its trip, its line, its stops and an alternative stop; a disruption reaches its whole
  expanded scope; a schedule reaches its line, a line its stops, and a stop only itself. Paused and unrelated
  subscriptions get nothing. Preferences filter by event type: no row means every type, and an empty list means
  none. A disruption's `type` decides its event type, and a reinstated trip follows its `status`. A capacity
  change notifies nobody. A passenger who follows the trip, its line and all its stops gets one notification,
  and a redelivery adds none. A change at `2026-10-25T01:30:00Z`, the night Lisbon leaves summer time, keeps
  that instant as `occurred_at`, read back as `2026-10-25 01:30:00` in UTC with the session in Lisbon, and
  `delivered_at` is the database's `now()` inside the delivery, between two reads of the database clock around
  it. The snapshot is the event's data.
- Command: `CI=true TEST_POSTGRES_URL=... python -m pytest -q notification/tests/integration/test_delivery.py`
  (13 passed), with the 13 tests the task names. `python -m ruff check` passed.
- Found while applying: read in `Europe/Lisbon`, the stored instant is the second 01:30 of that night
  (`fold=1`), and Python never finds such an ambiguous time equal to one in another zone (PEP 495). The stored
  value was right. The test compares it in UTC and checks the `fold`.
- Independent check (mutation, NFR-TST-09): each change below was made to the statement in `repository.py`,
  the file was run and restored (`diff` clean afterwards).
  - `s.active` removed: `test_fr_not_01_paused_or_unrelated_subscription_not_notified` failed (1 failed).
  - `p.account_id IS NULL OR` removed: 9 failed, every test where a passenger has no preferences row.
  - The preferences condition replaced by `true`: the four preference tests failed.
  - `occurred_at` replaced by the current time: the FR-NOT-04 test failed (1 failed).
  - `DISTINCT` removed: 13 passed. This mutant is equivalent. A row repeated within one `INSERT ... ON
    CONFLICT DO NOTHING` is skipped by the unique key `(account_id, event_id)`, so a passenger still gets one
    notification and the count is still 1. `DISTINCT` stays, as TD-004 describes, and the unique key backs it.
- Exit code: 0
- Verdict: PASS

### 3.3 Failures with the worker

- Claim: with the worker against a real RabbitMQ 4 and PostgreSQL 17, a database that drops during the delivery
  statement rolls back the whole transaction: after the retries of 1, 2, 4 and 8 s the worker exits with 1, the
  change is still in the queue, and neither a processed record nor a notification exists. The restarted worker
  delivers it once, and a further run adds nothing. A redelivery after a lost acknowledgement is a duplicate and
  adds no second notification. A worker stopped after two of five changes and restarted delivers each of the
  five once. A trip event caused by a disruption, arriving before the disruption's event, adds nothing; the
  disruption's event gives the passenger who follows the trip and its line one notification.
- Command: `CI=true TEST_POSTGRES_URL=... TEST_RABBITMQ_URL=... python -m pytest -q
  notification/tests/integration/test_event_worker.py` (13 passed), with
  `test_fr_not_04_database_down_change_delivered_once_after_recovery`,
  `test_nfr_rel_01_redelivery_after_commit_delivers_no_second_notification`,
  `test_fr_not_05_restart_mid_queue_delivers_each_change_once` and
  `test_fr_not_03_trip_event_caused_by_disruption_adds_no_notification`. The database-down case makes
  `deliver` raise `psycopg.OperationalError` inside `db.connect`, because #86's
  `test_fr_not_05_database_down_event_stays_in_queue` already covers an unreachable database.
- Independent check (mutation): with `caused_by_disruption` returning `False`, the caused-trip test failed
  (1 failed); restored.
- Exit code: 0
- Verdict: PASS

### 3.4 Log line

- Claim: the worker's outcome line for an accepted change is `<event type> <event id>: accepted, <n>
  notifications`, as JSON with the event's `correlation_id`, and no account id appears in any captured log,
  pika's included. `Result.describe()` gives it since 3.1.
- Command: `test_nfr_obs_01_accepted_change_logged_with_count_without_account_ids` in the same run (two
  passengers matched through the trip and a stop; one JSON line with `accepted, 2 notifications` and
  `corr-delivery`).
- Independent check (mutation): with `describe()` ignoring the count, the test failed (1 failed); restored.
- Exit code: 0
- Verdict: PASS

### 4.1 End to end

- Claim: `core.trip.cancelled`, published through core's `EventPublisher` and routed by the broker's
  declarative definitions (loaded with `infra/rabbitmq/load-definitions.sh`), is consumed by notification's
  worker and listed by `GET /api/v1/notifications` for the passenger who subscribed to the trip's line through
  `POST /api/v1/subscriptions`: `event_type` `cancellation`, `change_type` `core.trip.cancelled`,
  `event_version` 1, and the trip as snapshot. The response follows `notification-v1.yaml`. Another passenger's
  list is empty. `delivered_at` is less than 60 s after `occurred_at`, and `occurred_at` is the event's.
- Command: `CI=true TEST_POSTGRES_URL=... TEST_RABBITMQ_URL=... RABBITMQ_URL=... RABBITMQ_MANAGEMENT_URL=...
  python -m pytest -q tests/integration/test_core_to_notification_delivery.py` (2 passed), with
  `test_fr_not_02_core_change_reaches_passenger_history` and `test_nfr_prf_03_delivered_within_60_seconds`.
  `python -m ruff check` passed.
- Exit code: 0
- Verdict: PASS

### 5.1 Documentation

- Claim: `docs/notification.md` says matching and delivery are implemented, and that until core relays its
  outbox no event reaches notification. A new "Who is notified" section gives the targets of each event family
  with a link to ADR-010, the caused trip events, preferences, paused subscriptions, one notification per
  passenger and change, the two accepted limits, and that delivery is one statement in the event's transaction
  with `occurred_at` and `delivered_at`. The event type table follows TD-003: `core.trip.reinstated` by its
  status, and no `core.trip.updated`, which the text below it explains. The worker section says fresh events are
  delivered in their transaction, how a database failure during delivery behaves, and gives the log line
  `accepted, 2 notifications`. The data and test sections name delivery and the new end-to-end test. The
  sentences on the queue's bindings and the dead-letter policy are left as they are, because #120 corrects them.
- Command: `grep -c` over the document finds `core.trip.` (10), `core.disruption.` (5), `core.schedule.` (4),
  `core.line.` (8), `core.stop.` (7), `cause_disruption_id` (2), `delivered_at` (3) and `ADR-010` (2). No row of
  the event type table names `core.trip.updated` (count 0). The snapshot table still lists `.updated` for trips,
  because the history contract still allows that change type; nothing writes it any more.
- Exit code: 0
- Verdict: PASS

### 6.1 Full validation and compose smoke check

- Claim: CI's checks pass on the branch after the merge of `main` with #98, #121 and #122 (`c9cd7de`). In the
  compose topology a passenger registered and logged in through core, subscribed to a line through notification,
  and listed in `GET /api/v1/notifications` both a `core.trip.delayed` for a trip of that line published to the
  broker and a `core.line.updated` that core's own outbox dispatcher published after staff renamed the line
  through core's API, each well within 60 s of its `occurred_at`.
- Commands and results:
  - The first run of the full suite, on `ee36d06` before the merge, had 3 failures, and a second run had 4. The
    network event test expected the bare `accepted` that 3.1 changed (fixed in the merge). The compatibility
    gate failed because `origin/main` had moved to #98, whose schedule v2 contracts the branch did not have yet
    (fixed by the merge). Two tests that use the shared `notification.core-events.v1` queue failed only in full
    runs and passed alone, in their files together, with coverage and with every conftest. Another session's
    worktree (`feat/accept-schedule-events-v2`) was testing against the same containers at that time, so the
    validation below ran on a private pair.
  - Merge of `origin/main` (`c9cd7de`): conflicts in `docs/notification.md` (both paragraphs kept) and at the
    end of `notification/tests/integration/test_event_worker.py` (both blocks kept). The accepted outcomes
    expected by #122's worker tests and by `tests/integration/test_core_to_notification_events.py` now carry
    `, 0 notifications`, since none of those tests has a subscriber.
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `openspec validate --all --strict`: 11 passed, exit 0.
  - `docker compose --env-file .env.example config`: exit 0.
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification` with
    `EVENT_CONTRACT_BASE_REF` at `origin/main` (`71260e1`) and the private containers: 1223 passed, 1 skipped
    (417 integration tests collected), exit 0. Line coverage: `notification/events/matching.py`,
    `repository.py` and `service.py` 100%, `notification/worker.py` 98%.
- Compose smoke (`zsh smoke-mnd.zsh`, a separate project `-p metro-smoke-mnd`, an env file from
  `infra/dev_keys.py` in the session scratchpad and the local RabbitMQ cookie override), on `c9cd7de`:
  1. The first `up` failed: `core-migrate` and `notification-migrate` both exited 1 just after their databases
     turned healthy on new volumes. `notification-migrate` alone then exited 0, and the next `up` started
     everything; the failure did not repeat. This looks like a start-up race outside this change and is noted
     only.
  2. `notification-worker` and `core-dispatcher` were healthy. A staff account came from
     `core.accounts.bootstrap_staff`; staff created two stops and a line through `/api/v1/admin/*`. A passenger
     registered (201), logged in and subscribed to the line through notification (201).
  3. `core.trip.delayed` for a trip of that line, built from the contract's example without a cause and
     published with core's `EventPublisher` from the dispatcher's container: listed as `delay`,
     `core.trip.delayed`, `event_version` 1, `delivered_at` 0.39 s after `occurred_at`.
  4. Staff renamed the line (`PATCH /api/v1/admin/lines/{id}`, 200). Core's outbox dispatcher published
     `core.line.updated`, listed as `schedule_change`, `event_version` 2, 0.16 s after `occurred_at`.
  5. A second passenger's list was empty. The worker logged `accepted, 1 notification` for both changes and
     `accepted, 0 notifications` for the two stop and one line creations, each with its `correlation_id`.
  6. No access token, password, or URL with a password appeared in the 49 log lines of core, core-dispatcher,
     notification and notification-worker, and the passenger's account id did not appear in notification's
     logs. Core's own log line `Account registered account_id=...` names it, which is core's design, not this
     change. `down -v` removed the project's containers and volumes, and the env file was deleted.
- Exit code: 0 for every command above, after the merge.
- Re-run on `f5a93bf`, after #105 and #120 came in through `main`: 1302 passed, 1 skipped (see 6.3).
- Verdict: PASS

### 6.2 Review

- Claim: this file has one entry per task with the command run, its exit code and a verdict, and mutation checks
  of the matching rules (2.1), the delivery decision (3.1), the delivery statement (3.2), the caused-trip rule
  and the log count (3.3, 3.4).
- Command: `openspec validate add-notification-matching-and-delivery --strict`.
- Exit code: 0
- Verdict: PASS

### 6.3 Review follow-ups

- Claim: after the review of `6d3e1a4` on #129, TD-005 says that a database outage is retried in the worker and
  keeps the event queued, and that since #122 any other error while handling a valid event, delivery included,
  goes through the retry queue to `notification.core-events.v1.dlq`, which the worker's code does
  (`retry_on=(db.DependencyUnavailable,)`, then `retry_later` for any other exception). Its rejected alternative
  now says why an outage must not reach the dead-letter queue. `docs/notification.md` says the same. The
  `ChangeType` description of `notification-v1.yaml` says that `core.trip.updated` is no longer produced and
  stays listed for compatibility; only the description changed.
- Command: `grep` finds `Since #122 the worker retries` in `design.md`, `never through the retry queue` next to
  the new sentence on other errors in `docs/notification.md`, and `grep -n "longer produced"
  contracts/openapi/notification-v1.yaml` finds line 510 (the phrase wraps after `is no`);
  `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main) python -m pytest -q tests/test_contracts.py` (238
  passed); `python -m pytest -q notification/tests -m "not integration"` (278 passed);
  `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra` (passed);
  `openspec validate --all --strict` (11 passed).
- Merge after #120: while these follow-ups were local, GitHub's branch update merged `main` with #120 into the
  PR branch (`e3db0ee`). It is merged into them in `f5a93bf`, where #120's schedule event tests now expect
  `accepted, 0 notifications`, since none of them has a subscriber. CI's command on `f5a93bf`, with
  `EVENT_CONTRACT_BASE_REF` at `origin/main` (`58cd45e`) and private PostgreSQL 17 and RabbitMQ 4 containers
  with the definitions loaded: 1302 passed, 1 skipped (466 integration tests collected), exit 0. Ruff, `openspec
  validate --all --strict` (11 passed) and `docker compose --env-file .env.example config` also exit 0.
- Exit code: 0
- Verdict: PASS

### 6.4 Merge after #126 and the ADR number

- Claim: #126 merged on 2026-12-09 with `docs/adr/010-staff-ticket-consultation.md`, while this branch's matching
  ADR was also ADR-010. `main` is merged in `e691d75` without conflict. The matching ADR is now
  `docs/adr/011-matching-from-event-relations.md`, titled ADR-011, with a line saying it was approved on #43 as
  ADR-010. `docs/notification.md`, `notification/events/matching.py`, both matching test modules, line 71 of
  `openspec/config.yaml` (the matching decision) and this change's design, proposal and tasks name ADR-011.
  #126's files, including its ADR-010 reference at line 76 of `openspec/config.yaml`, are unchanged. The
  evidence of 1.1, 1.2 and 5.1 above keeps ADR-010 and the old path, as the commands ran then.
- Command: `git grep -c "ADR-010" -- . ':!openspec/changes/archive'` finds #126's ADR, its two change files and
  `openspec/config.yaml` (1), the note in the new ADR (1), the notes in `design.md` (1) and `proposal.md` (1),
  task 6.4 (3) and `review.md` (12: 7 in the evidence above, 5 in this entry); `git grep -c "ADR-011"`
  finds the renamed references, among them `docs/notification.md` (2) and `openspec/config.yaml` (1). With `EVENT_CONTRACT_BASE_REF` at `origin/main`
  (`2a5746e`): `python -m pytest -q -m "not integration"` (848 passed, 466 deselected), `python -m pytest -q
  notification/tests -m "not integration"` (287 passed), `python -m ruff check shared core ticketing
  notification tests testsupport conftest.py infra` (passed), `openspec validate --all --strict` (12 passed,
  with #126's change). The integration tests were not re-run locally: only comments and docstrings changed in
  them, and CI runs them on the head.
- Exit code: 0
- Verdict: PASS

## Summary

| Claim | Verdict |
|---|---|
| ADR-010 approved by the core owner on #43, Accepted (1.1) | PASS |
| Project context lists the matching decision (1.2) | PASS |
| Targets and event types of every core event (2.1) | PASS |
| Delivery in the event's transaction, with the count (3.1) | PASS |
| Acceptance against a real database through the application role (3.2) | PASS |
| Delivery under database failure, redelivery, restart and caused trip events (3.3) | PASS |
| Count in the log, no account ids (3.4) | PASS |
| Core's publisher to the passenger's history within 60 s (4.1) | PASS |
| Documentation (5.1) | PASS |
| Full validation and compose smoke, including a change made through core's API (6.1) | PASS |
| Review follow-ups: failure wording and the `ChangeType` description (6.3) | PASS |
| Merge after #126, matching ADR renumbered to ADR-011 (6.4) | PASS |
| A trip or disruption change committed in core reaches its passengers | DEFERRED |
| Web's text for the changed event types | DEFERRED |

## Deferred

| Claim | Why it could not run | Follow-up |
|---|---|---|
| A trip or disruption change committed in core reaches its passengers | Core's API can change a line, a stop, a schedule or a trip's capacity, and the smoke check followed a line change. Delays, cancellations and diversions come from disruptions (#116, #53), not merged. Schedule events are version 2 since #98, which notification accepts since #120 merged on 2026-12-09. | After #116 merges, the same smoke check with a disruption registered through core's API. |
| Web's text for the changed event types | Web's history screen (#118, which closed #60) shows "A cancelled trip you follow runs again." for every `core.trip.reinstated`. With TD-003, a reinstated trip with status `cancelled` is a `cancellation` (the trip still does not run), and one with status `scheduled` comes back from a withdrawal. Web is the web owner's code. | #130, assigned to the web owner: the sentence for `core.trip.reinstated` follows `event_type`. `core.trip.updated` is no longer delivered, so its sentence stays unused. |
