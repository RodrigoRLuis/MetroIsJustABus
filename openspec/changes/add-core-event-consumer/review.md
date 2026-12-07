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
