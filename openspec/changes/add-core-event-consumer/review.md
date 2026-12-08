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

### 6.1 Full validation and compose smoke check

- Claim: CI's checks pass on `0c06222`. In the compose topology the worker becomes healthy and processes events
  with their `correlation_id`. It rejects a malformed message and goes on. While its database is down it keeps
  the event in the queue, exits, restarts and shows as unhealthy, then processes the event when the database is
  back. The API stays ready while the worker is stopped or failing.
- Commands and results (CI's checks, on `0c06222`):
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `python -m pytest -q -m "not integration"`: 432 passed, exit 0.
  - CI's command, `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL` (see the session environment): 571 passed (139 integration),
    exit 0. That is 94 more than the baseline, 20 of them integration tests. Line coverage:
    `notification/events/` 100%, `notification/worker.py` 99% (the line left is `sys.exit` under
    `__main__`), total 99%.
  - `openspec validate --all --strict`: 8 passed, 0 failed, exit 0.
  - `docker compose --env-file .env.example config --quiet`: exit 0. The worker's healthcheck resolves to
    interval 5 s, timeout 3 s, retries 2.
- Compose smoke: a separate project (`-p claude-notif-smoke`), an env file with generated keys and passwords in
  the session scratchpad, and the local RabbitMQ cookie override. Core does not publish yet, so the events were
  copies of the contract examples. They went to notification's queue from a one-off container of the worker's
  image inside the compose network.
  1. On `929b924`, the API and the worker were healthy about 8 s after `up`. The worker logged
     `Notification worker 0.1.0 (commit 929b924) consuming notification.core-events.v1.`
  2. `core.trip.cancelled` (`smoke-42-a`) was `accepted`. A body that is not JSON was rejected with `the body is
     not JSON` and logged at `ERROR`. `core.stop.updated` (`smoke-42-b`) was then `accepted`, and the queue was
     at 0.
  3. With `notification-db` stopped, `core.trip.delayed` (`smoke-42-dbdown`) was published. Every run logged
     `the database is unavailable after 5 attempts; the event is back in the queue and the worker exits.`, and
     compose restarted the worker about every 15 s. The queue held 1 message, and `GET :8002/health` answered
     `{"component":"notification","status":"ready"}`. After `notification-db` started, the event was
     `accepted` within 2 s, and the queue was at 0. Two longer gaps between restarts were the Mac's idle sleep
     (`pmset -g log`: sleep at 16:42:37, wake at 16:45:53), not the worker.
     **Defect:** the worker never showed as unhealthy. It restarted 17 times and was `healthy` 5 s after each
     start. See the rework below.
  4. With `notification-worker` stopped, the worker had exited with code 0 (SIGTERM) and `GET :8002/health` was
     ready. `core.disruption.registered` (`smoke-42-stopped`) waited in the queue (1 message). After the worker
     started, the event was `accepted` within 4 s, and the queue was at 0.
  5. `core.account.deleted` with a new account id logged `account data deleted: 0 subscriptions,
     0 notification_preferences, 0 notifications`. The account id appeared 0 times in the 127 log lines of the
     API and the worker.
  6. On `0c06222`, after the rework, the worker was healthy after a fresh start with `retries: 2`. With
     `notification-db` stopped and `core.trip.delayed` (`smoke-42-dbdown-2`) published, the status went to
     `starting` and then to `unhealthy` 10 s after each of three restarts, while the API stayed ready and the
     queue held the event. `notification-db` started at 16:59:49. The event was `accepted` at 16:59:51, the
     worker was `healthy` at 16:59:53, and the queue was at 0.
  7. No password from the env file and no `amqp://` or `postgresql://` URL appeared in the API's and the
     worker's logs (127 lines on `929b924`, 38 on `0c06222`). `down -v` removed every container and volume of
     the project, and the env file with the key pair was deleted.
- Rework (`0c06222`). The worker touched its heartbeat when it connected, so every restart looked fresh. Docker
  also resets the health status on every restart, and with `retries: 10` (50 s) a run that exits after about
  15 s never reached unhealthy. The worker now touches the heartbeat only when it waits for a message and after
  an event. The healthcheck has `retries: 2` and no start period. New tests:
  - `test_nfr_obs_04_restarting_into_the_same_failure_keeps_heartbeat_stale`: two simulated restarts into an
    unreachable database leave the heartbeat's time unchanged;
  - `test_nfr_obs_04_worker_turns_unhealthy_within_one_failing_run`: interval × retries is less than the
    retries' 15 s of waits, and there is no start period.

  The spec scenario "Worker cannot make progress" was right, and the code now meets it. TD-007 in `design.md`
  and the health paragraph of `docs/notification.md` now describe the mechanism: no heartbeat on connecting,
  two failed checks, and the status alternating between starting and unhealthy while the database is down. The
  intent of TD-007 is unchanged. The notification owner (JSimoes04) agreed to this design text on 2026-12-07,
  before the push.
- Independent check (mutations, restored afterwards):
  - touching the heartbeat on connecting, or before handling an event: the new worker test failed;
  - `retries: 10`, `retries: 3`, or a 20 s start period: the new deployment test failed.
- Exit code: 0 for every command above.
- Verdict: PASS (after the rework in `0c06222`)

### 6.2 Review summary

Deferred claims:

| Claim | Why it is deferred | Follow-up |
|---|---|---|
| End to end: a change committed in core reaches the worker | Core has its outbox table, but nothing relays it to the broker yet. One test publishes through core's `EventPublisher` and its real routing, and the smoke published contract examples. | Core's outbox relay adds the test from a committed core change to `processed_events`. |
| A real `core.account.deleted` from core | Core does not publish it yet (#83 is open). The contract's example and the integration and smoke tests use the contract. | #83, then the end-to-end check above. |
| Rejected messages are kept for inspection | They are dropped with an `ERROR` line holding the reason and the `event_id` (TD-002). A dead-letter queue changes core's queue declaration. | A dead-letter queue, agreed with the core owner. Closed on 2026-12-08 by #75: see "Update after merging #84's branch with #75". |
| No writes after an account's deletion | An access token stays valid for up to 30 minutes (ADR-005). A subscription created with it after the deletion was processed would stay. | With the core owner: refuse writes for deleted accounts, or delete again when the last token expires. |
| `add-subscriptions-and-preferences` and `add-notification-history` are on `main` | PRs #81 and #84 are open. This branch starts from #84's branch. | Merge #81, then #84, then merge `main` into this branch, without a rebase, and re-run CI before merging. |
| `make test-integration` itself | Under OrbStack RabbitMQ needs its Erlang cookie passed as an argument, which the Makefile does not do. The same pytest command ran against equivalent containers. | This PR's CI job on Linux runs the integration suite. |

Verdicts: 1.1 PASS, 1.2 PASS, 2.1 PASS, 3.1 PASS, 4.1 PASS, 4.2 PASS, 5.1 PASS, 5.2 PASS, 6.1 PASS, 7.1 PASS
(at the end). The deferred claims above have follow-ups.

Defects and rework during apply:

- The compose smoke found the worker healthy throughout a database outage (6.1). The code was fixed in
  `0c06222` and covered by two new tests. TD-007 and the docs describe the mechanism, and the owner agreed to
  the TD-007 text before the push.
- The `fromisoformat` guard was untested, because no RFC 3339 value fails in Python (2.1). A test with a
  permissive validator now drives it.
- The daylight-saving test first failed on its own comparison (PEP 495 `fold`) and on a wrong field name
  (3.1). Both were fixed in the test.
- `test_nfr_rel_06_equal_occurred_at_is_not_stale` moved from the unit tests to the integration tests, as
  recorded in `tasks.md` (3.1).
- Two mutations hung tests instead of failing them: ignoring SIGTERM (4.1) and requeueing a malformed message
  (4.2). The fake broker and the integration test now fail instead of hanging.
- Line-length and import-order errors in new files were reported by ruff and fixed before each commit.

Requirements delivered: FR-NOT-05 (consumer side: no event lost or applied twice while notification is
stopped, restarting or without its database), FR-ACC-05 (notification's data, on the contract's event),
NFR-COM-02, NFR-COM-03, NFR-COM-05, NFR-COM-06, NFR-COM-08, NFR-REL-06, NFR-AVL-01, NFR-AVL-04, NFR-SEC-06,
NFR-SEC-08, NFR-DAT-01, NFR-DAT-03, NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-DEP-08.

Validation of this record: `openspec validate add-core-event-consumer --strict` (exit 0) with every task in
`tasks.md` marked done.

## Update after merging #84's branch again (2026-12-07)

- `main` gained #85 (ticket type management), which conflicted with #81 in the CI install line. #81 resolved
  it, #81's branch was merged into #84's, and #84's branch (`6ad5e33`) was merged into this one, without a
  rebase and without conflicts. `EXPECTED_TABLES` has the ticketing tables exactly as on `main` plus the five
  notification tables, and the install line covers core, ticketing and notification. The `jsonschema` and
  `rfc3339-validator` pins of `notification/requirements.txt` equal core's. Afterwards the branch differs from
  `main` only in the files of #81, #84 and this change.
- Re-validation on the merged branch, against new PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 599 passed (151
    integration), exit 0, with `notification/events/` at 100% and `notification/worker.py` at 99% line
    coverage;
  - `openspec validate --all --strict`: 8 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  #85 changed neither the compose file nor the notification image, so the compose smoke of 6.1 was not run
  again. Verdict: PASS.

## Update after merging #84's branch with core's auth module (2026-12-07)

- #83 merged into `main`, #81 adopted core's `shared/platform_common/auth.py`, and #84 followed (see their
  review.md). #84's branch (`2b45a0a`) was merged into this one, without a rebase. The only conflict was
  `docs/notification.md`: the resolution keeps #84's `JWT_PUBLIC_KEY` row (checked at startup), this change's
  `RABBITMQ_URL` row (`notification-worker` only), and this change's test commands, with `tests/test_auth.py`
  in place of the removed `tests/test_platform_auth.py`. This change's code needed no change: the worker does
  not import the Flask app, so it does not need `JWT_PUBLIC_KEY`.
- #83 also makes core write `core.account.deleted` to its outbox, in the transaction that anonymises the account.
  The event has `{"account_id": ...}` as data, which matches `core.account.deleted-v1.schema.json` that this
  worker validates. Nothing relays core's outbox to the broker yet (FEAT-CORE-07), so the deferred claim "A real
  `core.account.deleted` from core" stays deferred, now with that follow-up.
- Compose check, isolated project `metro-e2e86`, with a key pair from `infra/dev_keys.py` in a temporary env
  file, and `docker compose up --build -d core notification notification-worker`:
  - `notification-worker` became healthy with no restart.
  - Core's and notification's `/health` were ready, and `notification-migrate` exited 0.
  - A passenger registered and logged in through core. That token read the subscription list (`200`) and the
    notification history (`200`), and created a subscription (`201`), stored for the account of core's
    `GET /api/v1/accounts/me`.
  - With no token, the lists answered `401`, and so did the subscription list with the signature changed.
  - Neither the token nor the password appeared in the logs.
  - With the placeholder `JWT_PUBLIC_KEY`, the API container exited 1 naming the variable, not its value.
  - `down -v` removed the project, and the env file was deleted.

  Command: a scratchpad script (`e2e86.zsh`), exit 0. Verdict: PASS.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 679 passed (186
    integration), exit 0, with `notification/events/` at 100% and `notification/worker.py` at 99% line
    coverage;
  - `openspec validate --all --strict`: 10 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.


## Update after merging #84's branch with #75 (2026-12-08)

- `main` gained #75 (durable broker topology). #81's and #84's branches merged it, and #84's branch was merged
  here without a rebase. The merge had no conflicts: `docker-compose.yml` merged automatically, with core's
  broker settings from #75 and this change's `notification-worker` service unchanged.
- #75 closes the deferred claim "Rejected messages are kept for inspection". Core now applies a dead-letter
  policy to `notification.core-events.v1` through the Management API, without declaration arguments, so the
  worker's plain durable declaration of the queue stays compatible. A message the worker rejects without
  requeue goes to `notification.core-events.v1.dlq`. TD-002, its Non-Goals line and its risk, and the worker's
  section of `docs/notification.md` now say so. The code does not change.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management (the local test
  container now runs `rabbitmq:4-management-alpine`, as `make test-integration` does):
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `RABBITMQ_URL` and `RABBITMQ_MANAGEMENT_URL` set as in CI: 686 passed, 1 skipped (189 integration), exit 0.
    The skipped test is #75's broker restart test, which needs a dedicated compose broker; CI skips it too.
    `tests/integration/test_core_to_notification_events.py` now runs core's `declare_topology` with the
    Management API after the worker has declared the queue, and passes. Line coverage: `notification/events/`
    100%, `notification/worker.py` 99%;
  - `openspec validate --all --strict`: 10 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- The end-to-end check with compose (`e2e86.zsh`) ran again, with the env file built from the new
  `.env.example`, and gained a broker step:
  - as before: the worker healthy with 0 restarts, core's token accepted by the subscription and history
    endpoints, `401` without a token and with a changed signature, no token or password in the logs, and exit 1
    with the placeholder public key, without printing the value;
  - new: with the worker already consuming, core's `EventPublisher.declare_topology()` ran in the core container
    (exit 0), and one message whose body is not JSON was published to `core.events.v1` with the key
    `core.stop.updated`. The worker logged `Rejected a malformed message (event unknown): the body is not JSON`
    at `ERROR`, without the body. Afterwards `notification.core-events.v1.dlq` held 1 message,
    `notification.core-events.v1` held 0, one dead-letter policy for notification existed, and the worker was
    still healthy with 0 restarts.

  Command: a scratchpad script (`e2e86.zsh`), exit 0. Verdict: PASS.
- The planning documents no longer say that #83 is open. The context, a non-goal and a risk in `design.md`, and
  the core line of `proposal.md`, now say that core writes `core.account.deleted` to its outbox, which no relay
  publishes yet. Only these documents changed; `tasks.md` keeps task 6.2 as it was carried out.

## Update after merging #84's branch with #99, #102 and #91 (2026-12-08)

- `main` gained #99, #102 (event contract versioning) and #91. #81's and #84's branches merged them, and
  #84's branch was merged here without a rebase.
- Conflict and overlaps:
  - `notification/requirements.txt`: #102 added the same `jsonschema` and `rfc3339-validator` pins this change
    uses. One copy is kept, with this change's comment, which now also names #102.
  - `notification/Dockerfile`: #102 copies all of `contracts/` to `/app/contracts`, so this change's two
    copies of `contracts/events` and `contracts/schemas` were dropped. The worker reads the same path.
  - #102's `platform_common.events.validate_event` overlaps the worker's own validation (TD-002). The worker
    keeps its own: #102's messages quote the failing value, which TD-002 and NFR-SEC-06 forbid in logs, and
    #102 rejects unknown envelope fields, which the tolerant reader of `contracts/README.md` ignores.
- Since #102, `serialize_event` validates before serializing. `testsupport/core_events.body()` used it, so the
  tests that send broken events on purpose could no longer build them: `notification/tests/test_event_contract.py`
  failed to collect, and `test_nfr_obs_03_outcome_logged_with_correlation_id_and_without_account_id` failed.
  `body()` now writes core's wire format itself (compact JSON, sorted keys) without validating. The new
  `test_nfr_com_03_test_bodies_match_core_wire_format` checks, for each of the 19 event types, that it gives the
  same bytes as `serialize_event`. Independent check (NFR-TST-09): with `sort_keys=False` in `body()`, all 19
  cases failed; the file was restored from a copy, compared identical, and they passed.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`: 786 passed, 1 skipped (196 integration), exit 0.
    Line coverage: `notification/events/` 100%, `notification/worker.py` 99%;
  - `openspec validate --all --strict`: 9 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0;
  - #102's `python tests/smoke_event_contract_images.py`, after building the three images in an isolated
    compose project: each validated `core.trip.cancelled`, exit 0.
- The end-to-end check with compose (`e2e86.zsh`) ran again and every step passed, including the dead-letter
  step: one rejected message in `notification.core-events.v1.dlq`, the worker healthy with 0 restarts. Exit 0.

  Verdict: PASS.
- Found in this round, not fixed yet: the worker keeps one validator per `event_type`. Once a
  `<event_type>-v2.schema.json` sits next to v1, as #102 asks for a breaking change, the v2 validator replaces
  v1 and every v1 event of that type is rejected (checked on a copy of `contracts/` with a v2 of
  `core.line.updated`: the v1 example was rejected with `event_version: const 2`). Follow-up: key the
  validators by type and version, and reject versions notification does not handle, before core publishes a
  v2 event. Fixed the same day by task 7.1 (next section).

## 7.1 Event versions after #102 (2026-12-08)

- `load_contracts` in `notification/events/contract.py` now skips every event contract whose `event_version`
  is not `HANDLED_EVENT_VERSION` (1). A `<event_type>-v2.schema.json` next to v1 no longer replaces the v1
  validator, and a v2 event is rejected without requeue (`event_version: const 1`) until notification handles
  it. TD-002, a new scenario in `specs/notifications/spec.md`, task 7.1 and `docs/notification.md` record it.
- Tests: `test_nfr_com_08_a_new_event_version_does_not_replace_v1` and
  `test_nfr_com_08_an_event_version_notification_does_not_handle_is_rejected` build a copy of
  `contracts/events` and `contracts/schemas` with a v2 of `core.line.updated`. Independent check (NFR-TST-09):
  with the version check removed, both failed (2 failed); restored, `notification/tests/test_event_contract.py`
  had 65 passed.
- Re-validation, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`: 788 passed, 1 skipped, exit 0. Line coverage:
    `notification/events/` 100%, `notification/worker.py` 99%;
  - `openspec validate --all --strict`: 9 passed, exit 0.

  Verdict: PASS.

## Update after merging #84's branch with its review fixes (2026-12-08)

- #81 and #84 addressed their reviews, and #84's branch, which already had #81's, was merged here without a
  rebase and without conflicts. #84 now stores the core `event_version` with each notification (its TD-010).
  `notifications.event_version` is `NOT NULL`, so the insert in
  `test_nfr_dep_08_previous_release_tables_unchanged_by_005` now gives version 1. Without that change the test
  failed with `NotNullViolation`, as expected. Account deletion deletes rows whatever their version, so the
  worker does not change. The worker's v1-only validation (7.1) matches the v1 snapshots that `Notification`
  serves.
- Re-validation, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`: 792 passed, 1 skipped (200 integration), exit 0.
    Line coverage: `notification/events/` 100%, `notification/worker.py` 99%;
  - `openspec validate --all --strict`: 9 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- The compose end-to-end check (`e2e86.zsh`) did not run again in this round. The images change only by
  migration `004`, which the integration tests apply to a real PostgreSQL. The last run, after #102, passed
  every step.

  Verdict: PASS.

## Update after merging `main` with #93 (2026-12-08)

- #93 (core's network management) merged into `main`. Merging it here conflicted only in
  `tests/test_contracts.py`: #81's notification token test sits next to #93's new `error_codes` and
  `response_codes` helpers. The resolution keeps the test and uses #93's `error_code`, which replaces the one
  this branch had (`f5194c3`).
- Since #93, core writes its stop and line events with `event_version` 2. This worker rejects them
  (`event_version: const 1`, TD-002) until `accept-network-events-v2` (#106) merges. Nothing publishes them
  yet, because core's outbox relay does not exist (FEAT-CORE-07).
- Re-validation, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest`, with `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`: 944 passed, 1
    skipped, exit 0;
  - `openspec validate --all --strict`: 10 passed, exit 0.

  Verdict: PASS.

## 8.1 Foundation consumer evidence (2026-12-08)

- Claim: for notification, the foundation requirement "Event contracts are validated at producer and consumer
  boundaries" (`openspec/specs/platform-foundation/spec.md`) is met by the worker, not by the stub
  `notification/consumer.py`, which the worker never imports:

  | Scenario "Consumer rejects an invalid or unsupported event" | Notification's evidence |
  |---|---|
  | Raises an explicit contract validation error | `test_nfr_sec_08_malformed_messages_are_rejected` (bad envelope, bad data, type not routed, `event_version` 2: each raises `MalformedEvent` with its reason), `test_nfr_com_08_an_event_version_notification_does_not_handle_is_rejected` |
  | Does not invoke event processing | `test_nfr_com_03_event_that_breaks_its_contract_is_rejected_before_handling` (new: invalid envelope, invalid data, unsupported version), `test_nfr_sec_08_malformed_message_rejected_without_requeue`, and against RabbitMQ `test_nfr_sec_08_malformed_message_does_not_block_queue` |

- Command: `python -m pytest -q notification/tests/test_worker.py notification/tests/test_event_contract.py`
  (85 passed), `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`,
  and `CI=true python -m pytest -m "not integration"` with `EVENT_CONTRACT_BASE_REF=$(git rev-parse
  origin/main)` (664 passed).
- Independent check (mutation): with `parse` not validating (`error = None` in
  `notification/events/contract.py`), the three new cases failed; restored.
- The stub stays, and `tests/test_messaging.py` still imports it. #107 tracks removing it and rewriting the
  notification cases of that file against the worker, with the agreement of its authors.
- Integration tests were not run again: since the run above, only a unit test and planning artifacts changed.
  This PR's CI runs them.
- Exit code: 0 for every command above

  Verdict: PASS.

## Update after merging `main` with #81 and #84, before the archive (2026-12-08)

- `main` was merged here twice more, without a rebase and without conflicts:
  - after #81 merged (`efab59e`). This branch and `main` had two merge bases, which GitHub reported as a
    conflict, and the merge leaves `main` as the only one;
  - after #84 merged (`251cee4`), with #113. `add-subscriptions-and-preferences` and `add-notification-history`
    are archived on `main`, and the main specs `subscriptions` and `notifications` exist, so this change's
    delta has its target.
- This closes the deferred claim "`add-subscriptions-and-preferences` and `add-notification-history` are on
  `main`" of 6.2. `design.md` now records that #81 and #84 merged.
- `docs/notification.md` (`c128a5d`) says what the review of `d2da934` asked for. Since #93, core writes every
  stop and line event as version 2, which this worker rejects into `notification.core-events.v1.dlq`. Nothing
  publishes them before core's outbox relay (FEAT-CORE-07, #54), and #106 must be deployed before it ships.
- Corrected after the reviews of #84: five re-validation entries above said `EVENT_CONTRACT_BASE_REF` was "set
  to `origin/main`" or only "set". The compatibility gate accepts only a full commit SHA, and those runs used
  `$(git rev-parse origin/main)`. The entries now say so.
- Re-validation at `251cee4`, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA
    `b161d805fe2bcfae5c48bc1e80049e6551e980b0`: 984 passed, 1 skipped (298 integration), exit 0. Line
    coverage: `notification/events/` 100%, `notification/worker.py` 99%;
  - `openspec validate --all --strict`: 11 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- Before the archive, these match what was delivered, and no drift was found:
  - `requirements.md` (FR-NOT-05, FR-ACC-05 and the NFRs in the proposal);
  - `contracts/`: unchanged, because the worker reads core's event contracts as they are;
  - `docker-compose.yml`: the `notification-worker` service;
  - `docs/notification.md`: the event worker section.
- The other deferred claims keep their follow-ups: the end-to-end check and a real `core.account.deleted`
  from core wait for core's outbox relay (FEAT-CORE-07, #54); writes after an account's deletion stay with the
  core owner; and this PR's CI runs `make test-integration`'s suite on Linux.
- Exit code: 0 for every command above

  Verdict: PASS.
