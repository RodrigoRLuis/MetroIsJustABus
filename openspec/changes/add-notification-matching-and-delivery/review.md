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
