# Tasks

Assumptions recorded while planning (confirm in review):

- The core owner approves ADR-011 before implementation starts, and confirms that a disruption's `trip_ids`
  include every trip whose events carry its `cause_disruption_id`, and when `core.trip.updated` is published.
  If the decision changes, the design is updated with the notification owner's agreement before any code.
  Answered on 2026-12-08 by private message, then on #43: agreed, `trip_ids` only grow, and `core.trip.updated`
  is written only for a capacity change. The core owner also asked to record a second accepted limit (a line
  edit that recomputes trips) and to read a reinstated trip's `status`. TD-001 to TD-003 and the spec now say so.
- #81, #84 and #86 merge before this change. This branch starts from #86's branch and is updated from `main`
  once they are squash-merged. Confirmed: they merged on 2026-12-08 with #106, and `main` is merged here
  (`3d4ad5b`).
- No contract and no migration change: delivery fills the existing `notifications` table, and the history API of
  #84 reads it.
- Core does not relay its outbox to the broker yet (FEAT-CORE-07). Tests and the smoke check publish events to
  the broker themselves, and the end-to-end test publishes through core's `EventPublisher`. Changed while
  applying: #122 added core's outbox dispatcher, merged here in `c9cd7de`, so the smoke check of 6.1 also
  follows a line change made through core's API.
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL` with
  `database_factory`, and a real RabbitMQ through `TEST_RABBITMQ_URL`, as in #86.

## 1. Decision

- [x] 1.1 Ask the core owner to approve `docs/adr/011-matching-from-event-relations.md` and to confirm the two
  assumptions above. Record the answer and set the ADR's status to Accepted, or stop and revise the design.
  Verify: the ADR says Accepted and review.md links the approval. Changed while planning: the answer came first by
  private message on 2026-12-08, and the ADR, design and spec follow it; the core owner posted the same answer on
  #43 that day. (Refs: FR-NOT-01, NFR-COM-04, TD-001, TD-002)
- [x] 1.2 Move the matching question out of the open decisions of `openspec/config.yaml` into a matching
  decision that names ADR-011, as #91 did for the payment step and ADR-009. Keep the sentence that notification
  needs no passenger contact data (ADR-007). Verify: `grep -n 'ADR-011' openspec/config.yaml` finds the new
  line, the open decisions no longer name indirect matching, and `openspec validate --all --strict` exits 0.
  Added while applying, with the notification owner's agreement on 2026-12-08. (Refs: FR-NOT-01, NFR-MNT-02,
  NFR-MNT-03)

## 2. Matching rules

- [x] 2.1 Add `notification/events/matching.py` with `targets_of(event)` and `interest_of(event)` per TD-001,
  TD-002 and TD-003. Verify: `notification/tests/test_matching.py` passes with
  `test_fr_not_01_trip_targets_trip_line_and_stops`, `test_fr_not_01_diverted_trip_targets_alternative_stop`,
  `test_fr_not_01_disruption_targets_expanded_scope`, `test_fr_not_01_schedule_line_and_stop_targets`,
  `test_fr_not_03_trip_event_caused_by_disruption_targets_nothing` and
  `test_fr_sub_03_event_type_of_interest_per_core_event` (every event type routed to notification, every
  disruption type, and none for `core.account.deleted`, `core.line.created`, `core.stop.created` and
  `core.trip.updated`) and `test_fr_sub_03_reinstated_trip_interest_follows_its_status` (`cancelled` to
  `cancellation`, `scheduled` to `schedule_change`, and none with a cause). Every
  example in `contracts/events/` gives targets of the three subscription types only. (Refs: FR-NOT-01, FR-NOT-03,
  FR-SUB-03, TD-001, TD-002, TD-003)

## 3. Delivery

- [x] 3.1 Add `EventRepository.deliver(...)` with the statement of TD-004, call it from `EventService.handle` for
  an accepted change with an event type and at least one target, and carry the count in `Result`. Verify:
  `notification/tests/test_event_service.py` passes with
  `test_fr_not_02_accepted_change_is_delivered_with_its_targets`,
  `test_fr_not_03_duplicate_or_stale_change_delivers_nothing` and
  `test_fr_not_01_change_without_interest_or_targets_delivers_nothing`. (Refs: FR-NOT-01, FR-NOT-02,
  FR-NOT-03, TD-004, TD-006, TD-008)
- [x] 3.2 Add acceptance tests against a real migrated database in
  `notification/tests/integration/test_delivery.py`. Verify: `test_fr_not_01_direct_match_on_trip`,
  `test_fr_not_01_indirect_match_through_line_and_stops`, `test_fr_not_01_diversion_reaches_alternative_stop`,
  `test_fr_not_01_disruption_reaches_expanded_scope`, `test_fr_not_01_schedule_line_and_stop_changes`,
  `test_fr_not_01_paused_or_unrelated_subscription_not_notified`, `test_fr_sub_03_preferences_filter_the_change`,
  `test_fr_sub_03_disruption_type_decides_event_type`, `test_fr_sub_03_reinstated_trip_by_its_status`,
  `test_fr_sub_03_capacity_change_notifies_nobody`, `test_fr_sub_03_empty_preferences_receive_nothing`,
  `test_fr_not_03_one_notification_through_several_subscriptions` and
  `test_fr_not_04_delivery_keeps_occurred_at_and_records_delivered_at_utc` (an event at `2026-10-25T01:30:00Z`).
  The application role is used, as in the deployed topology. (Refs: FR-NOT-01, FR-NOT-02, FR-NOT-03, FR-NOT-04,
  FR-SUB-03, NFR-DAT-03, NFR-TST-02, TD-001, TD-003, TD-004)
- [x] 3.3 Add failure tests with the worker against a real RabbitMQ and PostgreSQL, next to #86's worker tests.
  Verify: `test_fr_not_04_database_down_change_delivered_once_after_recovery`,
  `test_nfr_rel_01_redelivery_after_commit_delivers_no_second_notification`,
  `test_fr_not_05_restart_mid_queue_delivers_each_change_once` and
  `test_fr_not_03_trip_event_caused_by_disruption_adds_no_notification`. (Refs: FR-NOT-03, FR-NOT-04, FR-NOT-05,
  NFR-REL-01, NFR-TST-06, TD-002, TD-005)
- [x] 3.4 Log the count of delivered notifications in the worker's outcome line. Verify:
  `test_nfr_obs_01_accepted_change_logged_with_count_without_account_ids` (two passengers matched, the line says
  `accepted, 2 notifications` with the event's `correlation_id`, and neither account id appears in the captured
  logs). (Refs: NFR-OBS-01, NFR-SEC-06, TD-007)

## 4. End to end

- [x] 4.1 Add `tests/integration/test_core_to_notification_delivery.py`: publish `core.trip.cancelled` through
  core's `EventPublisher` with core's real routing, run the worker, and read the history through notification's
  API with each passenger's token. Verify: `test_fr_not_02_core_change_reaches_passenger_history` (the
  subscriber of the line lists it with `event_type` `cancellation`, `change_type` `core.trip.cancelled` and the
  trip as snapshot, validated against `notification-v1.yaml`; another passenger's list is empty) and
  `test_nfr_prf_03_delivered_within_60_seconds` (`delivered_at` less than 60 s after `occurred_at`). (Refs:
  FR-NOT-02, NFR-PRF-03, NFR-TST-04, TD-004)

## 5. Documentation

- [x] 5.1 Update `docs/notification.md`: which passengers a change reaches (TD-001, TD-002), how preferences
  apply, with the event type table of #81 changed for `core.trip.updated` and `core.trip.reinstated` (TD-003),
  delivery and its failure behaviour, and the log line. Verify: each event family, `cause_disruption_id`,
  `delivered_at` and ADR-011 are named in the document, and `core.trip.updated` is no longer in the table
  (`grep`). (Refs: NFR-MNT-03, TD-001 to TD-007)

## 6. Integration checks

- [x] 6.1 Run the full validation as CI does, plus a compose smoke check. Verify: `python -m ruff check shared
  core ticketing notification tests testsupport conftest.py infra`, `CI=true python -m pytest --cov=shared
  --cov=core --cov=ticketing --cov=notification`, `openspec validate --all --strict` and `docker compose
  --env-file .env.example config` exit 0. With the compose topology up, a passenger registered and logged in
  through core subscribes to a line, a `core.trip.delayed` for a trip of that line is published to the broker,
  and the passenger's `GET /api/v1/notifications` lists it within 60 s of its `occurred_at`. No account id or
  token appears in the logs. (Refs: NFR-CI-01, NFR-TST-02, NFR-TST-03, NFR-PRF-03, FR-NOT-02)
- [x] 6.2 Write `openspec/changes/add-notification-matching-and-delivery/review.md`: one entry per claim with the
  command, exit code and a PASS or DEFERRED verdict, including a mutation check of the matching rules and of the
  delivery statement (NFR-TST-09). Mark DEFERRED, with follow-ups: the end-to-end check from a change committed
  in core (FEAT-CORE-07, the outbox relay) and the notification screen in the web app (#60). Verify:
  `openspec validate add-notification-matching-and-delivery --strict` exits 0. (Refs: NFR-MNT-01, NFR-TST-07,
  NFR-TST-09)

- [x] 6.3 Apply the review of `6d3e1a4`. TD-005 and `docs/notification.md` say that only a database outage is
  retried in the worker and keeps the event queued, and that any other error during delivery follows #122's
  retry queue to the dead-letter queue. The `ChangeType` description of `notification-v1.yaml` says that
  `core.trip.updated` is no longer produced. Verify: `grep` finds the new sentences, and
  `python -m pytest -q tests/test_contracts.py -k notification`, `python -m pytest -q notification/tests -m "not
  integration"` and `openspec validate --all --strict` exit 0. Added while applying, with the notification
  owner's agreement on 2026-12-09. (Refs: FR-NOT-04, NFR-MNT-02, NFR-MNT-03, TD-005)

- [x] 6.4 Merge `main` after #126, which gives ADR-010 to staff ticket consultation, and renumber the matching ADR
  to ADR-011: `docs/adr/011-matching-from-event-relations.md`, its references in `docs/notification.md` and
  `notification/`, the matching decision of `openspec/config.yaml`, and this change's design, proposal and
  tasks. #126's files and its ADR-010 references stay as they are, and the evidence of 1.1 to 6.3 keeps the
  number it had when it ran. Verify: `git grep -n "ADR-010"` finds only #126's references, the notes on the
  former number and that evidence; `python -m pytest -q notification/tests -m "not integration"`, ruff and
  `openspec validate --all --strict` exit 0. Added while applying, with the notification owner's agreement on
  2026-12-09. (Refs: FR-NOT-01, NFR-MNT-02)

## Workflow follow-up

- Branch `feat/add-notification-matching-and-delivery`. Commits `<type>(notification): ...`, the ADR and specs
  under `spec(spec)`, each with the footer `Refs: <IDs>, add-notification-matching-and-delivery/<task>`.
- PR: stacked on #86 while #81, #84 and #86 are open, with the compare link to #86's branch. One approval from a
  reviewer who is not the author, with green CI, and the core owner's approval of ADR-011. Closes #43 and #44.
- Archive the change as the last commit of the PR when a human asks.
