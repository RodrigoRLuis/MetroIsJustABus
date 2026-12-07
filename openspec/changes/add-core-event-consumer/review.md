# Review: add-core-event-consumer

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-07): macOS, Python 3.11.15 in the venv used for the earlier notification changes
(core, notification and ticketing requirements, `pytest-cov` and `typeguard`, as the CI backend job installs).
Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against `postgres:17-alpine` on
`127.0.0.1:55432` and `rabbitmq:4-alpine` on `127.0.0.1:55672`, the containers and ports of
`make test-integration`. Under OrbStack RabbitMQ needs its Erlang cookie passed with
`RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS` and `RABBITMQ_CTL_ERL_ARGS`, so the containers were started by hand and the
Makefile's pytest command was run with `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL`. The planning artifacts were
approved by the notification owner (JSimoes04) before apply. The branch starts from
`feat/add-notification-history` at `a6ba56c`.

Baseline before any code change: CI's command on `a6ba56c`, `CI=true python -m pytest --cov=shared --cov=core
--cov=ticketing --cov=notification`: 477 passed (119 integration), exit 0 (recorded in
`add-notification-history/review.md`).

## Evidence

### 1.1 Statement timeout per caller

- Claim: `platform_common.db.connect` takes an optional `statement_timeout_ms`. Without it the timeout is still
  150 ms, so existing callers are unchanged. A caller can raise it: a 300 ms query fails with the default and
  succeeds with 2000 ms.
- Command: `python -m pytest -q tests/test_platform_db.py tests/integration/test_platform_db.py` (5 passed,
  including the new `test_nfr_com_05_statement_timeout_can_be_raised_per_caller`), then
  `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`.
- Independent check (mutation): with `connect` ignoring the argument and always using 150 ms, the new test
  failed (1 failed, 2 passed); restored, 3 passed.
- Exit code: 0, 0 (ruff first reported one E501 in the new test comment, fixed before the commit)
- Verdict: PASS

### 1.2 Migration `005_latest_changes`

- Claim: `005_latest_changes` creates `latest_changes` with one row per resource (primary key
  `(resource_type, resource_id)`), a `CHECK` that allows only `line`, `stop`, `trip`, `schedule` and
  `disruption`, and `NOT NULL` columns. The application role can insert, update and delete through `002`'s
  default privileges. The migration runner applies 001 to 005 once, rolls them back and reapplies them, and a
  database at the previous release (001 to 004) keeps its tables and accepts the previous release's writes
  after 005.
- Command: `python -m pytest -q notification/tests/integration/test_latest_changes_schema.py
  tests/integration/test_migrations.py` (22 passed: the three new tests and every migration case of the three
  backends, with `latest_changes` in `EXPECTED_TABLES["notification"]`), then ruff.
- Independent check (mutation): without the `CHECK` constraint,
  `test_nfr_rel_06_latest_changes_rejects_unknown_resource_type` failed (1 failed, 2 passed); restored, the
  schema and notification migration tests passed again.
- Exit code: 0, 0 (ruff first reported one E501 in the new test docstring, fixed before the commit)
- Verdict: PASS

### 2.1 Event contracts

- Claim: `notification/events/contract.py` takes the 19 event types and the queue `notification.core-events.v1`
  from the contracts' `x-consumers` and `x-queues`. It accepts every contract example, and reads an
  `occurred_at` with an offset as an instant. It rejects with `MalformedEvent`:
  - a body that is not UTF-8, not JSON or not an object;
  - an unknown event type or one not routed to notification (`core.trip.scheduled`), or no event type;
  - `event_version` 2, an `event_id` that is not a UUID, an `occurred_at` that is not an RFC 3339 date-time;
  - a missing envelope field, data that is not an object, data without its id.

  It ignores unknown envelope and data fields and keeps unknown data fields in the event. A reason never contains
  a value from the message. The rejected `event_id` is kept for the log only when it is a UUID, and the
  correlation id is cut to 100 characters. The image built from `notification/Dockerfile` loads the contracts
  from `/app/contracts`.
- Command: `python -m pytest -q notification/tests/test_event_contract.py` (42 passed), ruff over CI's paths,
  `docker compose --env-file .env.example build notification`, then in that image
  `python -c "from notification.events.contract import load_contracts, parse; ..."`, which printed
  `notification.core-events.v1 19` and parsed a `core.account.deleted` event.
- Independent check (mutations), each restored afterwards:
  - keeping unknown envelope keys (strict reader): 1 failed;
  - no format checker: 2 failed;
  - reasons built from jsonschema's messages, which quote values: 10 failed;
  - accepting every contract instead of notification's: 40 failed;
  - not catching `fromisoformat` errors: at first all 40 tests passed. A comparison of `rfc3339-validator` with
    `datetime.fromisoformat` found no value that the first accepts and the second rejects, so the guard was
    untested. `test_nfr_sec_08_occurred_at_python_cannot_read_is_rejected` now drives it with a permissive
    validator, and the mutation fails 1 test. So does accepting a naive `occurred_at`.
- Exit code: 0 for each command (ruff first reported line-length and import-order errors in the new files, fixed
  before the commit)
- Verdict: PASS

### 3.1 Event handling

- Claim: one transaction per event first records the `event_id`, so a duplicate does nothing else. It then
  deletes the account's data on `core.account.deleted`, or moves `latest_changes` forward for the line, stop,
  trip, schedule or disruption. A change older than the newest one for the same resource is `stale`. An equal
  `occurred_at` is not stale, and other resources are not affected. Instants are compared as instants: with
  sessions in `Europe/Lisbon`, a change at 01:10 winter time (01:10Z) is newer than one at 01:30 summer time
  (00:30Z) on 2026-10-25, for a trip whose stops run to `24:35`. A failure after the record, or in the middle of
  an account deletion, rolls everything back, so nothing is recorded or deleted and the redelivery applies the
  event. Account deletion removes only that account's subscriptions, preferences and notifications. It keeps
  no row that names the account, and its result text holds counts only.
- Command: `python -m pytest -q notification/tests/test_event_service.py
  notification/tests/integration/test_event_service_database.py` (17 passed), then ruff over CI's paths.
- Independent check (mutations), each restored afterwards:
  - `<` instead of `<=` in the staleness condition: 1 failed;
  - no staleness condition: 2 failed;
  - comparing `occurred_at::text` instead of instants: 1 failed (the daylight-saving test);
  - not checking the processed record: 4 failed;
  - not deleting notifications: 2 failed;
  - a deletion not scoped to the account: 1 failed.
- Deviation from tasks.md, corrected there: `test_nfr_rel_06_equal_occurred_at_is_not_stale` is an integration
  test and not a unit test, because the rule lives in the SQL and a fake store would only test itself.
  `test_nfr_rel_06_older_change_after_newer_is_stale` was added at the same level.
- Rework: the daylight-saving test first failed on its own assertion. PostgreSQL returned 01:10 with `fold=1` in
  `Europe/Lisbon`, and PEP 495 makes such a value unequal to every other zone's datetime. The test now converts
  to UTC before it compares. The first run also failed on a wrong field name in the test (`departure_time`
  instead of the contract's `local_time`).
- Exit code: 0, 0 (ruff first reported line-length errors in the new files, fixed before the commit)
- Verdict: PASS

### 4.1 Worker

- Claim: `notification/worker.py`:
  - declares the contract's queue as durable, without bindings, and consumes with `prefetch_count` 1;
  - acknowledges each event only after `handle_event` has committed;
  - rejects a malformed message without requeue, logs it at `ERROR`, and goes on with the next event;
  - retries a database failure after 1, 2, 4 and 8 s; if every attempt fails, it nacks the event back to the
    queue and exits with status 1;
  - on any other error, nacks with requeue and stops (status 1 through `main`);
  - retries the broker connection after the same delays, then exits with status 1;
  - reconnects after a lost connection, and a redelivered event is handled again;
  - exits after 5 broker sessions in a row that end without progress;
  - finishes the current event on SIGTERM, then cancels and closes;
  - touches its heartbeat file while it consumes. `--healthcheck` passes only if that file changed less than
    15 s ago.

  Each event uses `db.connect` with a 2 s statement timeout. The broker connection has a 2 s socket timeout and
  makes one attempt per retry. Every outcome is one JSON line with the event's `correlation_id`. Account
  deletion logs counts only. A missing `RABBITMQ_URL` exits with status 1 before any connection is made.
- Command: `python -m pytest -q notification/tests/test_worker.py` (16 passed with a fake broker that follows
  RabbitMQ's redelivery rules and an injected sleep), then ruff over CI's paths. Coverage of the unit tests and
  the event-service integration tests together: `notification/worker.py` 99%. The two lines left are
  `handle_event`'s success path, which 4.2 runs against PostgreSQL, and `sys.exit` under `__main__`.
  `notification/events/` is at 100%, after adding the tests for the branches that coverage showed missing: an
  `account_id` in upper case (`pattern`), an `event_id` that is not a string, contracts with no notification
  queue, the configuration error, and closing a lost connection.
- Independent check (mutations), each in a subprocess with a 60 s limit and restored afterwards:
  - acknowledging before handling;
  - requeueing a malformed message;
  - no nack after the database retries;
  - one database attempt;
  - six sessions before exiting;
  - dropping the event after a bug;
  - event data in the log line;
  - no heartbeat;
  - not retrying database errors.

  Each made at least one test fail. Ignoring SIGTERM hung the test until the 60 s limit, so the fake broker now
  fails a test after 200 idle waits, and that mutation then failed the test without hanging.
- Exit code: 0, 0 (ruff first reported line-length errors in the new files, fixed before the commit)
- Verdict: PASS

### 4.2 Acceptance and failure tests with the real broker

- Claim: against RabbitMQ 4 and PostgreSQL 17, each test on its own queue:
  - three events published while no worker runs wait in the durable queue and are all processed when the worker
    starts;
  - a worker stopped after two of five events leaves three in the queue, and the next worker processes exactly
    those three;
  - with the database unreachable, the worker retries after 1, 2, 4 and 8 s, exits with status 1, and leaves the
    event in the queue. The log does not contain the database password. A worker with the database back then
    processes the event;
  - the same event published twice is `accepted` once and then a `duplicate`;
  - a real connection closed after the commit and before the acknowledgement makes the broker redeliver the
    event, which the new connection takes as a `duplicate` and acknowledges, with one processed record and one
    `latest_changes` row;
  - a cancellation at 10:05 followed by a delay at 10:00 for the same trip gives `accepted`, then `stale`, and
    the newest change stays the cancellation;
  - a message that is not JSON, between two valid events, is rejected once without requeue, and both valid
    events are processed;
  - `core.account.deleted` through the queue deletes one passenger's subscription, preferences and notification,
    keeps the other passenger's, and the log holds counts, not the account id.

  End to end: the worker starts first and declares `notification.core-events.v1`. Core's `EventPublisher` then
  declares its topology on the same queue without conflict and publishes four events. The worker processes the
  three routed to notification, and not `core.trip.scheduled`. The worker's queue (from the contracts) equals
  core's `NOTIFICATION_QUEUE`.
- Command: `python -m pytest -q notification/tests/integration/test_event_worker.py
  tests/integration/test_core_to_notification_events.py core/tests/integration/test_event_routing.py` (14 passed:
  8 worker tests, the end-to-end test, and core's 5 routing tests, which still pass beside them), then ruff
  over CI's paths.
- Independent check (mutations, each in a subprocess with a time limit, restored afterwards):
  - acknowledging before handling: 4 failed;
  - no duplicate check: 2 failed;
  - a non-durable queue: 8 failed;
  - declaring the queue with an argument core does not use: the end-to-end test failed, as core's declaration
    then conflicts;
  - requeueing a malformed message: the integration test first hung (the message came straight back). It now
    wraps the channel and fails on a second rejection, and the mutation then failed 1 test without hanging.
- Exit code: 0, 0 (ruff first reported line-length errors in the new test files, fixed before the commit)
- Verdict: PASS

### 5.1 Compose service

- Claim: `docker-compose.yml` has a `notification-worker` service:
  - the notification image and build, running `python -m notification.worker`;
  - `APP_VERSION`, `GIT_COMMIT`, `NOTIFICATION_DATABASE_URL` and `RABBITMQ_URL` only, and no port;
  - it waits for `notification-migrate` and a healthy `rabbitmq`, with `restart: unless-stopped`;
  - its healthcheck is `python -m notification.worker --healthcheck`.

  The `notification` service no longer receives `RABBITMQ_URL` and no longer waits for `rabbitmq`. No module of
  the API imports `pika` or reads `RABBITMQ_URL`. The existing deployment checks still pass unchanged
  (`JWT_PUBLIC_KEY` goes to ticketing and notification only, migration credentials go to the migrate step
  only).
- Command: `python -m pytest -q tests/test_notification_deployment.py tests/test_deployment_config.py` (4 passed),
  `docker compose --env-file .env.example config --quiet` (and `--services` lists `notification-worker`), ruff.
- Independent check (mutations, restored afterwards): putting back the API's dependency on `rabbitmq` failed 1
  test, and running the API command in the worker service failed 1 test.
- Exit code: 0, 0, 0
- Verdict: PASS. The healthcheck and the restart behaviour in running containers are checked in 6.1.

### 5.2 Documentation

- Claim: `docs/notification.md` now has:
  - the status with FEAT-NOT-03;
  - an "Event worker" section: the queue and where its event types come from, validation and rejection, the
    transaction per event with the effect of each event type, acknowledgement, staleness by instant, a failure
    table, health and logs;
  - `processed_events` and `latest_changes` in the retention table;
  - account deletion as implemented, with its known 30-minute token gap;
  - `RABBITMQ_URL` for the worker only and the worker's 2 s statement timeout;
  - the new test paths.

  `README.md` already describes notification as an "API/worker boundary" and was left unchanged.
- Command: `grep -c -E "notification-worker|latest_changes|core.account.deleted" docs/notification.md` (10
  matching lines).
- Exit code: 0
- Verdict: PASS
