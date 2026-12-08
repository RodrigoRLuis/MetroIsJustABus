# Review: add-notification-matching-and-delivery

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-08): macOS, Python 3.11.15 in the venv used for the earlier notification changes.
The branch starts from #86's branch and merges `main` after #81, #84, #86 and #106 merged (`3d4ad5b`).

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
