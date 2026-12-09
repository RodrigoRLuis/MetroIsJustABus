# Tasks

Assumptions recorded while planning (confirm in review):

- `add-subscriptions-and-preferences` (#81) and `add-notification-history` (#84) merge before this change. This
  branch starts from #84's branch and is updated from `main` once they are squash-merged.
- No contract changes: the worker consumes the existing `contracts/events/` and `contracts/schemas/` documents.
- Core does not publish in a deployed system yet. Tests publish to the broker themselves, and one test publishes
  through core's `EventPublisher`.
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL` with
  `database_factory`, and a real RabbitMQ through `TEST_RABBITMQ_URL`. Each worker test uses its own queue,
  except the end-to-end test, which uses core's real queue and resets it before and after.

## 1. Shared code and data

- [x] 1.1 Add an optional `statement_timeout_ms` argument to `platform_common.db.connect`, with the 150 ms
  default unchanged. Verify: `python -m pytest -q tests/test_platform_db.py` passes and the integration suite
  passes the existing `tests/integration/test_platform_db.py` cases, plus the new
  `test_nfr_com_05_statement_timeout_can_be_raised_per_caller` (a 300 ms query fails with the default and
  succeeds with 2000 ms). (Refs: NFR-COM-05, TD-005)
- [x] 1.2 Add `notification/migrations/005_latest_changes.sql` and `005_latest_changes.rollback.sql` per
  design.md (Data), and add `latest_changes` to `EXPECTED_TABLES["notification"]` in
  `tests/integration/test_migrations.py`. Verify: the integration suite passes the existing `test_nfr_dep_08_*`
  and `test_nfr_arc_04_*` cases for notification, plus `notification/tests/integration/test_latest_changes_schema.py`
  with `test_nfr_rel_06_latest_changes_rejects_unknown_resource_type`,
  `test_nfr_rel_06_application_role_can_write_latest_changes` and
  `test_nfr_dep_08_previous_release_tables_unchanged_by_005`. (Refs: NFR-REL-06, NFR-DEP-08, NFR-DAT-01,
  TD-004)

## 2. Event contracts

- [x] 2.1 Add `notification/events/contract.py`: load `contracts/events/` and `contracts/schemas/`, take the
  consumed event types and the queue name from `x-consumers` and `x-queues`, and turn a message body into an
  `Event` or raise `MalformedEvent` with a reason that holds no values. Add `jsonschema` and
  `rfc3339-validator` to `notification/requirements.txt`, and copy `contracts/events/` and `contracts/schemas/`
  in `notification/Dockerfile`. Verify: `notification/tests/test_event_contract.py` passes with
  `test_nfr_com_03_consumed_event_types_and_queue_come_from_contracts`,
  `test_nfr_com_03_every_consumed_event_example_is_valid`,
  `test_nfr_sec_08_malformed_messages_are_rejected` (not UTF-8, not JSON, not an object, unknown or
  `core.trip.scheduled` event type, `event_version` 2, `event_id` not a UUID, `occurred_at` not a date-time,
  data without its id), `test_nfr_com_08_unknown_fields_are_ignored` and
  `test_nfr_sec_06_rejection_reason_holds_no_values`; `docker compose --env-file .env.example build
  notification` exits 0. (Refs: NFR-COM-03, NFR-SEC-08, NFR-COM-08, NFR-SEC-06, TD-002, TD-009)

## 3. Event handling

- [x] 3.1 Add `notification/events/repository.py` and `service.py` per TD-003, TD-004, TD-006 and TD-008: one
  transaction per event that records the `event_id`, then either deletes the account's data or moves
  `latest_changes` forward, and returns the outcome (`duplicate`, `stale`, `accepted`,
  `account data deleted` with counts). Verify: `notification/tests/test_event_service.py` passes with
  `test_nfr_com_06_duplicate_event_has_no_effect`, `test_nfr_rel_06_older_change_is_stale`,
  `test_fr_not_05_fresh_change_is_accepted` and `test_fr_acc_05_account_deleted_deletes_account_data`; and
  `notification/tests/integration/test_event_service_database.py` passes with
  `test_nfr_com_06_processed_record_and_effect_commit_together`,
  `test_nfr_rel_06_older_change_after_newer_is_stale`, `test_nfr_rel_06_equal_occurred_at_is_not_stale`,
  `test_nfr_rel_06_changes_across_dst_ordered_by_instant` (a trip past midnight, `occurred_at` with offsets on
  2026-10-25), `test_nfr_rel_06_other_resource_is_not_stale`,
  `test_fr_acc_05_account_deleted_removes_only_that_accounts_data` and
  `test_fr_acc_05_failed_deletion_deletes_nothing`. (Refs: FR-ACC-05, FR-NOT-05, NFR-COM-06, NFR-REL-06,
  NFR-DAT-03, NFR-SEC-06, TD-003, TD-004, TD-006, TD-008)

## 4. Worker

- [x] 4.1 Add `notification/worker.py` per TD-002, TD-003, TD-005 and TD-007: connect with a 2 s socket timeout
  and retries after 1, 2, 4 and 8 s, declare the durable queue without bindings, consume with
  `prefetch_count` 1, acknowledge after commit, reject malformed messages without requeue, nack and exit 1
  after the database retries or on an unexpected error, reconnect after a lost connection, touch the heartbeat
  file, stop on SIGTERM, and log the version, commit and every outcome. Verify:
  `notification/tests/test_worker.py` passes with a fake broker and injected sleep:
  `test_fr_not_05_event_acknowledged_only_after_commit`,
  `test_nfr_sec_08_malformed_message_rejected_without_requeue`,
  `test_nfr_com_05_database_retried_with_backoff_then_requeued_and_exit`,
  `test_nfr_com_05_broker_unreachable_retried_with_backoff_then_exit`,
  `test_nfr_avl_04_lost_connection_reconnects_and_resumes`,
  `test_nfr_com_05_unexpected_error_requeues_and_exits`,
  `test_nfr_obs_03_outcome_logged_with_correlation_id_and_without_account_id`,
  `test_nfr_obs_04_heartbeat_touched_while_consuming` and
  `test_nfr_avl_04_sigterm_stops_after_current_event`. (Refs: FR-NOT-05, NFR-COM-05, NFR-COM-06,
  NFR-SEC-08, NFR-AVL-04, NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-SEC-06, TD-002, TD-003, TD-005, TD-007,
  TD-009)
- [x] 4.2 Add acceptance and failure tests against a real RabbitMQ and PostgreSQL in
  `notification/tests/integration/test_event_worker.py`, and an end-to-end test in
  `tests/integration/test_core_to_notification_events.py`. Verify: the integration suite passes
  `test_fr_not_05_events_published_while_worker_stopped_are_processed`,
  `test_fr_not_05_worker_restart_processes_remaining_events`,
  `test_fr_not_05_database_down_event_stays_in_queue`,
  `test_nfr_com_06_duplicate_event_applied_once`,
  `test_nfr_com_06_connection_lost_after_commit_not_applied_twice`,
  `test_nfr_rel_06_older_event_after_newer_is_stale`,
  `test_nfr_sec_08_malformed_message_does_not_block_queue`,
  `test_fr_acc_05_account_deletion_through_the_queue` and
  `test_nfr_com_02_core_publisher_reaches_notification_worker` (the worker declares the queue first, then
  core's `EventPublisher` declares its topology and publishes). (Refs: FR-NOT-05, FR-ACC-05, NFR-COM-02,
  NFR-COM-06, NFR-REL-06, NFR-SEC-08, NFR-TST-04, NFR-TST-06, TD-003, TD-004, TD-005)

## 5. Deployment and documentation

- [x] 5.1 Add the `notification-worker` service to `docker-compose.yml` (notification image and build,
  `python -m notification.worker`, `APP_VERSION`, `GIT_COMMIT`, `NOTIFICATION_DATABASE_URL`, `RABBITMQ_URL`,
  waits for `notification-migrate` and a healthy `rabbitmq`, `restart: unless-stopped`, heartbeat
  healthcheck), and remove `RABBITMQ_URL` and the `rabbitmq` dependency from the `notification` service.
  Verify: `tests/test_notification_deployment.py` passes with
  `test_nfr_obs_04_worker_runs_notification_image_with_healthcheck` and
  `test_nfr_avl_01_notification_api_does_not_depend_on_broker`, the existing `tests/test_deployment_config.py`
  passes unchanged, and `docker compose --env-file .env.example config` exits 0. (Refs: NFR-AVL-01,
  NFR-OBS-04, NFR-AVL-04, TD-001, TD-007)
- [x] 5.2 Update `docs/notification.md`: the worker and its compose service, how each event type is handled
  (validation, duplicates, stale changes, account deletion), failure behaviour and health, the retention of
  `processed_events` and `latest_changes`, and `RABBITMQ_URL` now going to the worker only. Verify: the
  document names `notification-worker`, `latest_changes` and `core.account.deleted` (`grep`). (Refs:
  NFR-MNT-03, NFR-DAT-01, TD-004, TD-006)

## 6. Integration checks

- [x] 6.1 Run the full validation as CI does, plus a compose smoke check. Verify: `python -m ruff check shared
  core ticketing notification tests testsupport conftest.py infra`, `python -m pytest -m "not integration"`,
  the integration suite against a real PostgreSQL 17 and RabbitMQ, `openspec validate --all --strict` and
  `docker compose --env-file .env.example config` all exit 0. With the compose topology up:
  - `notification-worker` is healthy, and an event published inside the compose network is processed and
    logged with its `correlation_id`;
  - a malformed message is rejected and the next event is processed;
  - with `notification-db` stopped, a published event stays in the queue, the worker exits and becomes
    unhealthy, and after `notification-db` starts the event is processed;
  - with `notification-worker` stopped, `GET :8002/health` is still ready.

  (Refs: NFR-CI-01, NFR-TST-02, NFR-TST-06, FR-NOT-05, NFR-AVL-01)
- [x] 6.2 Write `openspec/changes/add-core-event-consumer/review.md`: one entry per claim with the command, exit
  code and a PASS or DEFERRED verdict. Mark these DEFERRED, with follow-ups:
  - the end-to-end check from a committed core change (core's outbox relay);
  - a real `core.account.deleted` from core (#83);
  - a dead-letter queue (with the core owner);
  - writes made with a still-valid token after the account's deletion (with the core owner);
  - the merge of #81 and #84;
  - `make test-integration` locally, if the OrbStack RabbitMQ cookie issue remains.

  Verify: `openspec validate add-core-event-consumer --strict` exits 0. (Refs: NFR-MNT-01, NFR-TST-09)

## 7. Event versions after #102

- [x] 7.1 Load only the v1 contract of each event type in `notification/events/contract.py`, so that a
  `<event_type>-v2.schema.json` next to v1 neither replaces it nor makes v2 events valid (TD-002). Verify:
  `notification/tests/test_event_contract.py` passes with
  `test_nfr_com_08_a_new_event_version_does_not_replace_v1` and
  `test_nfr_com_08_an_event_version_notification_does_not_handle_is_rejected`, and both fail without the
  version check. (Refs: NFR-COM-08, NFR-COM-03, TD-002)

## 8. Foundation consumer evidence (core owner's review of `028d71e`)

- [x] 8.1 Check the foundation requirement "Event contracts are validated at producer and consumer boundaries"
  on the worker instead of the stub `notification/consumer.py`. Add
  `test_nfr_com_03_event_that_breaks_its_contract_is_rejected_before_handling` to
  `notification/tests/test_worker.py`: an event with an invalid envelope, invalid data or an unsupported
  version is rejected without requeue, with its reason, and never reaches `handle_event`. Map the requirement
  to the worker's tests in `review.md`. Open an issue for removing the stub with the authors of
  `tests/test_messaging.py`, and link it from `design.md` and `proposal.md`. Verify: the test passes, and fails
  when `parse` does not validate. (Refs: NFR-COM-03, NFR-TST-04, NFR-TST-09, TD-002)

## Workflow follow-up

- Branch `feat/add-core-event-consumer`. Commits `<type>(notification): ...`, each with the footer
  `Refs: <IDs>, add-core-event-consumer/<task>`.
- PR: one approval from a reviewer who is not the author, with green CI. The PR states the merge order (#81,
  #84, then this). It asks the core owner to review the reliance on core's queue declaration and the two
  follow-ups (dead-letter queue, writes after deletion). It asks the infrastructure owner to review the new
  compose service.
- Archive the change as the last commit of the PR when a human asks, then close #42.
