# Tasks

## 1. Decisions and contracts

- [x] 1.1 Write `docs/adr/003-jwt-verification.md` and `docs/adr/004-notification-data-and-channels.md` (status Proposed) recording the three decisions and their rejected alternatives; verify both files exist and are linked from `design.md`. (Refs: NFR-SEC-01, FR-NOT-01, FR-NOT-02, TD-001, TD-006, TD-008)
- [x] 1.2 Extend `contracts/openapi/notification-v1.yaml` with the subscription, preference and notification endpoints, schemas and error codes, and add `contracts/events/notification-consumed-event-v1.schema.json`; verify with `test_notification_openapi_document_is_well_formed` and `test_consumed_event_schema_accepts_and_rejects_samples`. (Refs: NFR-COM-03, NFR-TST-04, TD-001)

## 2. Persistence and configuration

- [x] 2.1 Add `notification/migrations/002_notification_service.sql` and the `notification.migrate` runner with advisory lock and `schema_migrations`; verify with `test_nfr_dep_08_migrations_apply_once_and_are_recorded` against PostgreSQL. (Refs: NFR-DEP-08, NFR-DAT-01, TD-009)
- [x] 2.2 Add PyJWT, jsonschema and PyYAML to `notification/requirements.txt`, and `JWT_SECRET` plus the worker settings to `.env.example`; verify `pip install -r notification/requirements.txt` succeeds in the notification image build. (Refs: NFR-SEC-01, TD-008)
- [x] 2.3 Implement the repository interface with a PostgreSQL implementation and an in-memory twin for tests; verify the shared repository-backed test suite passes against both. (Refs: NFR-TST-01, NFR-TST-02, TD-010)

## 3. Subscriptions and preferences API

- [x] 3.1 Implement JWT and role verification for `/api/v1`; verify with `test_nfr_sec_01_missing_or_invalid_token_is_unauthenticated` and `test_nfr_sec_01_non_passenger_role_is_forbidden`. (Refs: NFR-SEC-01, TD-008)
- [x] 3.2 Implement create, list, patch and delete subscriptions; verify with `test_fr_sub_01_passenger_subscribes_to_line_stop_and_trip`, `test_fr_sub_01_duplicate_subscription_is_conflict`, `test_fr_sub_01_invalid_subscription_input_is_rejected`, `test_fr_sub_02_passenger_lists_modifies_and_removes_subscriptions`, `test_fr_sub_02_target_change_colliding_is_conflict` and `test_fr_sub_02_other_passengers_subscription_is_not_found`. (Refs: FR-SUB-01, FR-SUB-02, NFR-SEC-08)
- [x] 3.3 Implement read and replace notification preferences with defaults; verify with `test_fr_sub_03_default_preferences`, `test_fr_sub_03_passenger_replaces_preferences` and `test_fr_sub_03_unsupported_channel_or_category_is_rejected`. (Refs: FR-SUB-03)
- [x] 3.4 Map database unavailability to 503; verify with `test_nfr_com_05_database_unavailable_returns_dependency_unavailable`. (Refs: NFR-COM-05)

## 4. Event processing

- [x] 4.1 Implement event parsing, category derivation and reference extraction; verify with `test_fr_not_01_event_categories_and_references` and `test_fr_not_05_malformed_event_is_rejected`. (Refs: FR-NOT-01, FR-NOT-05, TD-001, TD-002)
- [x] 4.2 Implement transactional event processing with matching and preferences; verify with `test_fr_not_01_direct_match_creates_notification`, `test_fr_not_01_indirect_match_through_line_and_stop`, `test_fr_not_01_no_match_and_paused_subscription_create_nothing`, `test_fr_not_01_irrelevant_event_is_recorded_without_notification`, `test_fr_not_02_disabled_channel_creates_nothing` and `test_fr_not_02_category_not_of_interest_creates_nothing`. (Refs: FR-NOT-01, FR-NOT-02, TD-003)
- [x] 4.3 Enforce one notification per account, event and channel; verify with `test_fr_not_03_duplicate_event_creates_no_second_notification`, `test_fr_not_03_several_matching_subscriptions_create_one_notification` and `test_fr_not_03_concurrent_processing_creates_one_notification` (PostgreSQL). (Refs: FR-NOT-03, NFR-REL-01, NFR-COM-06, TD-003)
- [x] 4.4 Ignore stale updates per subject; verify with `test_nfr_rel_06_stale_update_is_not_notified` and `test_nfr_rel_06_newer_update_is_notified`. (Refs: NFR-REL-06, TD-004)

## 5. Delivery and worker

- [x] 5.1 Implement the channel interface, the `in_app` channel and the delivery pass with status, attempts and backoff; verify with `test_fr_not_02_in_app_notification_is_delivered`, `test_fr_not_04_failed_delivery_is_retried_with_backoff`, `test_fr_not_04_retries_exhausted_marks_failed`, `test_fr_not_04_backoff_is_unaffected_by_daylight_saving_and_midnight` and `test_fr_not_04_crash_during_delivery_leaves_notification_pending`. (Refs: FR-NOT-02, FR-NOT-04, NFR-COM-05, NFR-DAT-03, TD-005, TD-006)
- [x] 5.2 Implement the worker loop: acknowledge after commit, reject malformed messages, reconnect with backoff, deliver while the broker is down, adopt existing topology; verify with `test_fr_not_05_event_is_acknowledged_only_after_commit`, `test_fr_not_05_processing_failure_leaves_event_unacknowledged`, `test_fr_not_05_worker_reconnects_with_backoff_and_keeps_delivering` and `test_fr_not_05_worker_adopts_existing_queue`. (Refs: FR-NOT-05, NFR-AVL-04, TD-007, TD-011)
- [x] 5.3 Verify against a real broker and database that events published while the worker is stopped are processed after it starts: `test_fr_not_05_events_published_while_worker_down_are_notified` (runs when `RABBITMQ_TEST_URL` and `NOTIFICATION_TEST_DATABASE_URL` are set). (Refs: FR-NOT-05, NFR-TST-02, NFR-TST-06)

## 6. History API

- [x] 6.1 Implement list and read notifications with pagination; verify with `test_fr_not_06_passenger_lists_and_reads_notification_history`, `test_fr_not_06_invalid_pagination_is_rejected`, `test_fr_not_06_other_passengers_notification_is_not_found` and `test_fr_his_01_notification_history_is_retained_after_later_events`. (Refs: FR-NOT-06, FR-HIS-01, NFR-SEC-01)
- [x] 6.2 Verify the implemented routes and response bodies against the OpenAPI document: `test_notification_api_matches_openapi_contract`. (Refs: NFR-COM-03, NFR-TST-04)

## 7. Deployment and documentation

- [x] 7.1 Run migrations at start in the notification image, add the `notification-worker` compose service and pass `JWT_SECRET`; verify with `docker compose --env-file .env.example config` and by starting the stack and seeing `notification` healthy and `notification-worker` consuming. (Refs: NFR-AVL-01, NFR-DEP-08, TD-007, TD-009)
- [x] 7.2 Make the CI backend job install `notification/requirements.txt` and provide PostgreSQL and RabbitMQ service containers with `NOTIFICATION_TEST_DATABASE_URL` and `RABBITMQ_TEST_URL`; verify the workflow file parses as YAML and the same commands pass locally. (Refs: NFR-TST-02, NFR-TST-06)
- [x] 7.3 Write `docs/notification-service.md` (API summary, event expectations, worker operation, recovery and rollback) and update the README; verify the documented commands run as written. (Refs: NFR-COM-03, NFR-DAT-01)

## 8. Integration verification and review

- [x] 8.1 Run the whole suite with real PostgreSQL and RabbitMQ, `ruff check`, and `openspec validate add-notification-service --strict`; all exit 0. (Refs: NFR-TST-02, NFR-TST-07)
- [x] 8.2 Run an end-to-end smoke test on the compose stack: create a subscription over REST, publish a core event to `core.events.v1`, and read the delivered notification over REST. (Refs: FR-NOT-01, FR-NOT-05, FR-NOT-06)
- [x] 8.3 Write `review.md` in the change folder and give each claim a PASS or DEFERRED verdict, with a reason and follow-up when deferred. (Refs: NFR-TST-07)

## Workflow follow-up

- Core owner confirms ADR-003 and ADR-004 and the consumed-event contract in the pull request.
- A reviewer who is not the author approves the pull request with green CI.
- After `add-message-broker` merges: change the default of `NOTIFICATION_EVENTS_QUEUE`, and reconcile `notification-consumed-event-v1.schema.json` with its per-event schemas.
- Open sub-issues under the ownership issue for: web screens, a second channel, FR-SUB-04 time windows, worker heartbeat and metrics.
- Archive the change as the last commit of the implementation pull request when a human asks.
