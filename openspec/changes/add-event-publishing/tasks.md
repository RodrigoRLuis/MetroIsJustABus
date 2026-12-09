# Tasks

Test files for the tests named below:

- **Unit tests** use fakes, an injected clock and a heartbeat path in `tmp_path`, and never sleep. They go in new
  `core/tests/test_worker.py` (scheduler), new `core/tests/test_relay.py` (it takes over the tests of
  `core/tests/test_dispatcher.py`) and new `core/tests/test_outbox_purge.py`.
- **Integration tests** run against real PostgreSQL and RabbitMQ, with the `integration` marker. They go in new
  `core/tests/integration/test_outbox_relay.py` (it takes over `test_outbox_dispatch.py`), new
  `core/tests/integration/test_outbox_purge.py` and new `core/tests/integration/test_event_publishing_acceptance.py`.
  Waits on the broker use `channel.consume(inactivity_timeout=…)` with a deadline.
- **Configuration and document tests:** `tests/test_deployment_config.py`, `tests/test_broker_topology.py` and new
  `tests/test_data_retention.py`.

Unit tests run with `make test`, integration tests with `make test-integration`.

## 1. Base branch

- [x] 1.1 Merge `origin/main` into `feat/add-event-publishing`.
  - Resolve conflicts in favour of `main` for `core/messaging.py`, `core/outbox.py`, `docker-compose.yml`,
    `openspec/specs/platform-foundation/spec.md` and the broker files.
  - Keep this branch's disruption and consultation work.
  - Verify that `core/dispatcher.py` and `shared/platform_common/heartbeat.py` exist, and that
    `core/migrations/` holds `009_outbox_dispatch` and `010_disruption_registration`.
  - Verify that `make test` and `make test-integration` pass before any change.
  - Verify that `openspec validate add-event-publishing --strict` no longer reports that archive would refuse the
    MODIFIED requirements.

  (Refs: NFR-REL-02)

## 2. Background worker

- [x] 2.1 Write `docs/adr/010-core-background-worker.md`: context, the decision of TD-001, the alternatives and why
  each was rejected, and the consequences (the service rename, the end of the exit on failure, where
  FEAT-CORE-08's anonymisation and #100's rolling generation will plug in). Link it from TD-001. Verify that the file
  exists and that `docs/adr/` has no other 010. (Refs: NFR-AVL-02, NFR-AVL-04, TD-001)
- [x] 2.2 Add `core/worker.py`:
  - a task type (name, interval, `run_once(now)` returning whether more work waits);
  - the scheduler's `run_once(now)`, with per-task `try/except Exception`, the backoff 1, 2, 4, 8, 8 … s, and
    for a task's expected outage errors `WARNING` below 5 consecutive failures, `ERROR` from the 5th, for any other
    exception `ERROR` at once (TD-001), logging the task name and error class only;
  - the heartbeat at `/tmp/core-worker-alive`, touched only while no task has 5 consecutive failures;
  - waiting until the next due time, at most 1 s, through the relay's broker connection when open;
  - SIGTERM stop; `main(argv)` with `--healthcheck` and the required `CORE_DATABASE_URL` and `RABBITMQ_URL`.

  Verify with these unit tests, which pass:
  - `test_nfr_avl_02_purge_runs_while_publishing_fails`
  - `test_nfr_avl_04_task_error_does_not_stop_other_tasks`
  - `test_nfr_com_05_relay_retries_every_8_s_after_backoff`
  - `test_nfr_obs_04_worker_unhealthy_after_5_failed_runs`
  - `test_nfr_obs_04_worker_healthy_again_after_success`
  - `test_nfr_obs_04_worker_healthcheck_reports_stale_heartbeat`
  - `test_nfr_avl_04_worker_needs_its_configuration`

  (Refs: NFR-AVL-02, NFR-AVL-04, NFR-OBS-04, NFR-COM-05, TD-001)

## 3. Outbox relay task

- [x] 3.1 Add `core/relay.py` as the `outbox-relay` task (interval 1 s).
  - Move the dispatcher's `publish_next`, `ensure_publisher`, `disconnect`, `PublishFailed` and `broker_parameters`
    there unchanged.
  - A run publishes until the outbox is empty, 100 events are published or a publish fails. A failure raises to the
    scheduler, with no sleep inside the run.
  - Move the #122 unit tests from `core/tests/test_dispatcher.py` to `core/tests/test_relay.py`, keeping their names
    where their behaviour is unchanged.
  - Rewrite `test_nfr_com_05_dispatcher_exits_after_last_attempt_with_event_pending` as
    `test_nfr_com_05_relay_keeps_retrying_with_event_pending`. The exit test
    `test_nfr_com_05_dispatcher_exits_when_broker_stays_unreachable` is replaced by the health test of 2.2. Note
    both in `review.md`.
  - Add `test_nfr_avl_02_relay_run_publishes_at_most_100`.

  Verify that `make test` passes. (Refs: NFR-REL-02, NFR-COM-05, NFR-COM-06, NFR-AVL-02, TD-002)
- [x] 3.2 In `core/messaging.py`, add `type=event["event_type"]` to the message properties, and nothing else.
  Verify with the unit test `test_fr_net_06_message_type_is_event_type`, which passes, and with an extension of the
  integration test of the delivered message's identity that asserts its `type`. (Refs: FR-NET-06, FR-DIS-06, TD-003)
- [x] 3.3 Add the lag check to the relay.
  - At most once every 60 s, and before publishing, query the oldest pending row's `event_id`, `correlation_id`
    and `occurred_at` (a new `Outbox.oldest_pending()`).
  - Log a `WARNING` with the ids and the age when the row is older than 60 s.
  - Keep #122's per-event log lines without event data.

  Verify with these unit tests, which pass:
  - `test_nfr_obs_01_lag_warning_after_60_s_once_a_minute`
  - `test_nfr_obs_01_no_lag_warning_under_60_s`
  - `test_nfr_obs_01_publish_log_has_no_event_data` (a `core.account.deleted` event; no `data` field in any
    record)

  (Refs: NFR-OBS-01, TD-005)
- [ ] 3.4 Remove `core/dispatcher.py` and `core/tests/test_dispatcher.py`.
  - Move `core/tests/integration/test_outbox_dispatch.py` to `test_outbox_relay.py`, driving the worker's relay.
  - Point `tests/integration/test_core_to_notification_events.py` at the relay.
  - Add these integration tests:
    - `test_nfr_rel_02_failed_event_holds_back_later_events` (an unroutable first event, then a routable one)
    - `test_nfr_com_06_two_workers_publish_each_event_once` (two relays on two threads, 50 rows, each `event_id`
      delivered once and marked once)
    - `test_nfr_rel_02_backlog_published_at_first_start` (rows days old, in `occurred_at` order)
    - `test_nfr_rel_02_restart_after_confirm_republishes_same_event_id`

  Verify that `git grep -n "core.dispatcher"` matches only archived changes, and that `make test-integration`
  passes. (Refs: NFR-REL-02, NFR-COM-06, FR-NET-06, FR-DIS-06, TD-002, TD-009)

## 4. Outbox purge task and retention

- [ ] 4.1 Add `core/migrations/011_outbox_retention.sql`
  (`CREATE INDEX outbox_events_published ON outbox_events (published_at) WHERE published_at IS NOT NULL`) and its
  rollback (`DROP INDEX IF EXISTS outbox_events_published`). Extend `core/tests/integration/test_core_schema.py` with
  a test that the index exists, and with an apply, rollback and reapply check. Verify with
  `make test-integration`. (Refs: NFR-DAT-01, NFR-DEP-08, TD-006)
- [x] 4.2 Add `Outbox.purge_published(cutoff, limit)` and `core/outbox_purge.py` as the `outbox-purge` task
  (interval 1 h): cutoff = `clock() - 7 days`, batches of 500 in their own transactions until a batch is short or
  the worker stops, and one `INFO` line with the count. Register it in `core/worker.py`. Verify with
  `test_nfr_dat_03_retention_counts_elapsed_time_across_clock_change`, which passes (published
  `2026-10-18T12:00:00Z`, purge at `2026-10-25T12:30:00Z`, deleted), together with a unit test that a pending
  event is never in the delete's predicate. (Refs: NFR-DAT-01, NFR-DAT-03, TD-004)
- [ ] 4.3 Add these integration tests in `core/tests/integration/test_outbox_purge.py`:
  - `test_nfr_dat_01_purge_keeps_pending_and_recent_events` (published 8 days ago, deleted; published 6 days ago
    and pending for 30 days, kept)
  - `test_nfr_dat_01_purge_deletes_2500_expired_events_in_batches`, which also records the slowest batch's time
  - `test_nfr_dat_01_purge_with_database_down_deletes_nothing`

  Verify that `make test-integration` passes and that the slowest batch stays under the 150 ms statement timeout.
  If it does not, lower the batch size and record the measurement in `review.md`. (Refs: NFR-DAT-01, TD-004)
- [ ] 4.4 Write `docs/data-retention.md` with core's table (TD-008). For each row, check what ends the data's
  active life and what enforces it against the code and migrations, and correct the planned row where it differs.
  Leave the audit row to FEAT-CORE-08. Add `test_nfr_dat_01_every_core_table_has_retention_policy` in
  `tests/test_data_retention.py`: every `CREATE TABLE` name in `core/migrations/*.sql`, excluding rollbacks,
  appears in the document. Verify that the test passes. (Refs: NFR-DAT-01, FR-HIS-01, FR-ACC-05, TD-008)

## 5. Deployment and operations

- [x] 5.1 In `docker-compose.yml`, rename `core-dispatcher` to `core-worker`:
  - command `["python", "-m", "core.worker"]`;
  - healthcheck `python -m core.worker --healthcheck`, with the same 5 s interval, 3 s timeout and 2 retries;
  - environment and dependencies unchanged;
  - update the comments on the `core` service.

  In `.github/workflows/ci-cd.yml`, add `--remove-orphans` to the production `up` and to both rollback `up`
  commands. Leave `.env.example` unchanged and confirm that every variable `core-worker` reads is listed.

  Update `tests/test_deployment_config.py` and `tests/test_broker_topology.py` for `core-worker`, and assert
  `--remove-orphans` in the production deploy. Verify that `make test` passes and that
  `docker compose --env-file .env.example config` lists `core-worker` and no `core-dispatcher`.
  (Refs: NFR-OBS-04, NFR-AVL-04, TD-007)
- [ ] 5.2 In `docs/broker-topology.md`, update only the publishing and operations section:
  - the service name and the `ps` and `logs` commands;
  - no exit after the retries, the unhealthy state instead, retries every 8 s, and the lag warning;
  - the purge;
  - removing an orphan `core-dispatcher` after a manual deploy.

  Leave the topology text unchanged. Verify that `git diff` on the file touches only that section, and that every
  command it shows runs as written against the local stack. (Refs: NFR-OBS-01, NFR-DAT-01, TD-005, TD-007)
- [ ] 5.3 Start the stack locally with `docker compose --env-file .env up --build -d --remove-orphans`.
  - Verify that `core-worker` turns healthy, that a stop created through the API appears in the worker's log as
    published, and that core's `/health` is ready.
  - Stop `rabbitmq`. Verify that `core-worker` turns unhealthy, that core's `/health` stays ready, and that a staff
    change still answers `201`.
  - Start `rabbitmq` again. Verify that the pending event is published and the worker turns healthy.

  Record the commands and their output in `review.md`. (Refs: NFR-OBS-04, NFR-AVL-02, NFR-AVL-04, TD-001, TD-007)

## 6. Acceptance across the change

- [ ] 6.1 Add these acceptance tests in `core/tests/integration/test_event_publishing_acceptance.py`, each through
  core's real API, a `run_once` of the worker, and the real broker:
  - `test_fr_net_06_stop_created_event_reaches_notification_queue` (in notification's queue, not in ticketing's)
  - `test_fr_dis_06_disruption_registered_event_reaches_notification_queue`
  - `test_nfr_avl_02_staff_change_accepted_while_broker_down` (the worker runs against an unreachable broker; the
    staff request answers `201` and the event stays pending)

  Verify that `make test-integration` passes. (Refs: FR-NET-06, FR-DIS-06, NFR-REL-02, NFR-AVL-02, TD-009)
- [ ] 6.2 Write `openspec/changes/add-event-publishing/review.md`:
  - a PASS or DEFERRED verdict with evidence (command, exit code) for each requirement and scenario of the delta
    spec;
  - the two rewritten #122 tests (3.1) and the purge batch measurement (4.3);
  - closing the DEFERRED delivery claims, each with the test that now covers it:
    - "Network events reach notification through the broker" (`add-network-management`)
    - "Schedule and trip events reach RabbitMQ" (`add-schedules-and-trips`)
    - "Notification and v2 schedule events" (`add-disruption-management` follow-ups), which depends on #120
  - DEFERRED with follow-ups: audit anonymisation (FEAT-CORE-08, #55), rolling trip generation (#100), metrics and
    alerting (NFR-OBS-02, NFR-OBS-05).

  Verify that `openspec validate add-event-publishing --strict` passes and that `make test` and
  `make test-integration` pass. (Refs: FR-NET-06, FR-DIS-06, NFR-REL-02, NFR-DAT-01)

## Workflow follow-up

- Open the PR against `feat/add-disruption-management` (#116), or against `main` once #116 is merged, referencing
  #54, and fill in the AI usage section.
- Deploy only after #120 is merged.
- Archive as the last commit of the implementation PR, when a human asks.
