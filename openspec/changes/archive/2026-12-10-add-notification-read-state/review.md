# Review: add-notification-read-state

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-10): macOS 26.7.3, Python 3.11.15 in the venv used for the earlier notification
changes (CI uses 3.11, the image 3.12). Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran
against `postgres:17-alpine` and `rabbitmq:4-management-alpine` started by hand on a private pair of ports (57432
and 57672), with the broker's definitions loaded by `infra/rabbitmq/load-definitions.sh`. Other test containers
on this machine (ports 55432 and 56432) belonged to other sessions and were not used. The branch
`feat/add-notification-read-state` starts from `main` at #155 (`410ebcb`).

The notification owner approved the proposal, specs, design and tasks on 2026-12-10 before any code (`c4fae05`).

## Evidence

### 1.1 Contract

- Claim: before any code (`6ec5d14`), `contracts/openapi/notification-v1.yaml` has `markNotificationRead` on
  `POST /api/v1/notifications/{notification_id}/read`, `markNotificationsRead` on `POST
  /api/v1/notifications/read` and `getUnreadNotificationCount` on `GET /api/v1/notifications/unread-count`. Each
  has `x-feature: FEAT-NOT-06`, `x-consumers: [web]`, passenger security, and `401`, `403` and `503`, plus `400`
  and `404` where the spec lists them. They had `x-implemented: false`, and 3.3 set it to `true`. The
  `MarkNotificationsRead` (`{up_to}`, a `utc_instant`) and `UnreadNotificationCount` (`{unread}`, an integer of at
  least 0) schemas are new. `Notification` has a required `read_at` that is a `utc_instant` or `null`, and the
  examples show both. The descriptions of `Notification` and `getNotification` say that only `read_at` changes.
- Command: `python -m pytest -q tests/test_contracts.py` (291 passed). New tests:
  `test_fr_not_06_read_state_operations_declared`, `test_nfr_dat_03_mark_read_up_to_takes_only_a_utc_instant`
  (a local time, `+01:00`, `+00:00`, seven fractional digits, a missing and an extra field are all rejected),
  `test_nfr_dat_03_read_at_is_a_utc_instant_or_null`, and `test_nfr_com_08_notification_keeps_previous_fields`
  (the seven earlier fields of `Notification` with their types, and the list and read parameters, unchanged;
  neither operation takes a body). `test_nfr_sec_01_notification_endpoints_require_passenger_token` now counts
  13 operations. `test_nfr_com_03_contract_examples_validate` validates the new examples.
  `python -m ruff check tests/test_contracts.py` passed. (`ruff format --check` already reports this file on
  `main`, and CI runs only `ruff check`.)
- Exit code: 0
- Verdict: PASS

### 2.1 Storage

- Claim: `notification/migrations/007_read_state.sql` (`3386187`) adds `read_at TIMESTAMPTZ NULL`, the check
  `notifications_read_after_delivery` (`read_at IS NULL OR read_at >= delivered_at`) and `GRANT UPDATE (read_at)`
  to `notification_app`. The table-level `REVOKE UPDATE` of 004 stays. It sets `read_at = now()` on every row
  with `delivered_at <= now()`, and creates `notifications_account_unread_idx ON notifications (account_id,
  delivered_at) WHERE read_at IS NULL`. The rollback revokes the grant and drops the index and the column, and
  the check with it.
- Command: `python -m pytest -q -m integration notification/tests/integration/test_notifications_schema.py` (23
  passed), with:
  - `test_fr_his_01_application_role_cannot_update_notification_content`, renamed from
    `..._cannot_update_notifications`: each of the nine content columns, and `read_at` set together with
    `snapshot`, fail with `InsufficientPrivilege`, and the row is unchanged;
  - `test_fr_his_01_application_role_can_set_read_at`: the row inserted as the previous release inserts it is
    unread, and setting `read_at` leaves every other column unchanged;
  - `test_fr_his_01_read_at_before_delivery_rejected`: one microsecond before `delivered_at` is a
    `CheckViolation`;
  - `test_fr_not_06_history_before_migration_starts_read`: migrations 001 to 006, then three delivered and one
    held notification over two accounts, then 007. The delivered ones have `read_at >= delivered_at`, and the
    held one has `null`;
  - `test_nfr_dep_08_007_creates_unread_index_and_column_grant` and `test_nfr_dep_08_read_state_rollback`: after
    the rollback the column, index, check and column grant are gone, the content still cannot be updated, and 007
    applies again.

  `python -m pytest -q -m integration tests/integration/test_migrations.py notification/tests/integration`: 156
  passed, and 3 failed in `test_notification_endpoints.py`. The contract of 1.1 already required `read_at`,
  which the code returned only from 3.1 on. Those 3 passed after 3.1.
- Independent check (mutation, NFR-TST-09): each change below was made to 007, the schema tests were run and the
  file was restored (`cmp` clean afterwards). Each one failed at least one test.
  - No `GRANT UPDATE (read_at)`: 3 failed.
  - No backfill: 1 failed.
  - Check replaced by `CHECK (true)`: 2 failed.
  - Index without `WHERE read_at IS NULL`: 1 failed.
- Exit code: 0
- Verdict: PASS

### 3.1 `read_at` in the history

- Claim: the repository reads `read_at`, and `notification(row)` returns it in UTC with `Z`, or `null`
  (`d992b62`).
- Command: `python -m pytest -q notification/tests -m "not integration"` (358 passed), with
  `test_nfr_dat_03_read_at_returned_in_utc`: both 01:30 of Lisbon on 2026-10-25, `fold` 0 and 1, give
  `00:30:00Z` and `01:30:00Z`. Integration: `test_notification_endpoints.py` (19 passed), with
  `test_fr_not_06_new_notification_is_unread` and `test_nfr_dat_03_read_at_returned_in_utc`. The 3 tests that
  failed after 1.1 pass.
- Exit code: 0
- Verdict: PASS

### 3.2 Body checks and UTC instants

- Claim: `json_object` moved from `notification/subscriptions/api.py` to `notification/api_support.py`
  unchanged. `parse_utc_instant` accepts the contract's `utc_instant` (a `Z` suffix and up to six fractional
  digits, kept to the microsecond), and rejects any other form with `RequestInvalid` (`c0cb7ac`). Hours stop at
  23 in the pattern: Python 3.11 rejects `24:00:00`, but newer versions read it as midnight of the next day, so
  the pattern keeps the rule the same on every version.
- Command: `python -m pytest -q notification/tests/test_subscription_api.py` (70 passed), and `python -m pytest
  -q notification/tests -m "not integration"` (377 passed), with
  `test_nfr_dat_03_utc_instant_parsed_to_the_microsecond` (5 cases) and
  `test_nfr_sec_08_up_to_that_is_not_a_utc_instant_is_invalid` (14 cases: a local time, `+01:00`, `+00:00`,
  seven digits, a lower-case `z`, a space for `T`, `24:00`, a leap second, 2026-02-30, a date only, an empty
  string, a number, `null` and a list). The body cases (missing or extra field, not an object, not JSON) are
  route tests of 3.3.
- Exit code: 0
- Verdict: PASS

### 3.3 Marks and count

- Claim: the three operations are implemented and marked `x-implemented: true` (`dfd0059`).
  - `mark_read` runs one conditional `UPDATE ... SET read_at = now() WHERE id AND account_id AND delivered_at <=
    now() AND read_at IS NULL`, then the scoped find of the history. No row from the find answers `404`.
  - `mark_read_up_to` runs `UPDATE ... WHERE account_id AND read_at IS NULL AND delivered_at <= LEAST(up_to,
    now())`, then the count.
  - The count is `count(*)` over unread, delivered rows.

  Each request is one transaction (`platform_common.db.connect`). The routes check the token, then the input,
  then open the database.
- Command, unit: `python -m pytest -q notification/tests/test_notification_api.py` (65 passed). The token and
  `503` tests now cover all five routes. New tests:
  - `test_nfr_sec_01_token_is_checked_before_up_to`;
  - `test_fr_not_06_malformed_up_to_returns_400` (10 bodies);
  - `test_fr_not_06_up_to_body_that_is_not_json_returns_400`;
  - `test_fr_not_06_unread_count_route_is_not_a_notification_id`.

  `test_notification_service.py` (29 passed) checks the service against a fake store.
- Command, integration: `python -m pytest -q -m integration
  notification/tests/integration/test_notification_endpoints.py` (37 passed). There is one test per scenario of
  the three ADDED requirements:
  - `test_fr_not_06_mark_one_notification_read`;
  - `test_nfr_com_06_mark_read_twice_keeps_first_read_at`;
  - `test_nfr_sec_01_mark_other_passengers_notification_returns_404`;
  - `test_fr_not_06_mark_held_notification_returns_404`;
  - `test_fr_not_06_each_passenger_has_own_read_state`;
  - `test_fr_not_06_read_up_to_newest_clears_count` (`up_to` echoes a `delivered_at` with microseconds);
  - `test_fr_not_06_read_up_to_leaves_later_notifications_unread` (one microsecond before a delivery leaves it
    unread);
  - `test_nfr_sec_01_read_up_to_leaves_other_passengers_unread`;
  - `test_fr_not_06_future_up_to_leaves_held_notification_unread`;
  - `test_nfr_dat_03_read_up_to_on_night_clocks_go_back` (00:30Z and 01:30Z on 2026-10-25);
  - `test_nfr_com_06_concurrent_read_up_to_sets_read_at_once`, for both marks. A second transaction is blocked
    on the first one's row locks, and after the commit every `read_at` is the first one's;
  - `test_fr_not_06_unread_count`, `test_fr_not_06_unread_count_without_notifications` and
    `test_fr_not_06_held_notification_counts_once_delivered`;
  - `test_nfr_prf_01_unread_count_long_history`: 10,000 notifications, 50 of them unread. `EXPLAIN` uses
    `notifications_account_unread_idx`, and the count answers under 500 ms;
  - `test_nfr_com_05_mark_read_database_unavailable_changes_nothing`: with the table locked, the three operations
    pass the 150 ms statement timeout and answer `503 DEPENDENCY_UNAVAILABLE` with the request's correlation id.
    Nothing was marked.

  `test_nfr_com_03_notification_endpoints_match_contract` now calls every documented status of the five
  operations and validates each body. `test_nfr_com_03_implemented_routes_match_contract` passes with the three
  operations implemented.
- Independent check (mutation, NFR-TST-09): each change below was made to `notification/notifications/
  repository.py`, `test_notification_endpoints.py` was run with `-x`, and the file was restored (`cmp` clean).
  - `mark_read` without `read_at IS NULL`: killed by `test_nfr_com_06_mark_read_twice_keeps_first_read_at`.
  - `mark_read` without `delivered_at <= now()`: killed by `test_fr_not_06_mark_held_notification_returns_404`.
  - `mark_read_up_to` without `read_at IS NULL`: killed by the concurrent test.
  - `delivered_at <= up_to` without `LEAST(..., now())`: killed by the future `up_to` test.
  - `<` for `<=`: killed by `test_fr_not_06_read_up_to_newest_clears_count`.
  - The count without the delivered filter, or without the unread filter: each killed.
  - `mark_read` without `account_id`: it survived the first run. The API's `404` rolls the transaction back, so
    no endpoint shows the difference. `test_nfr_sec_01_mark_read_statement_touches_only_own_notification` now
    calls the repository with another account and commits, and it kills this mutant.
- Exit code: 0
- Verdict: PASS

### 3.4 Account deletion

- Claim: the deletion test's accounts have one read notification and the rest unread. Deleting one account
  deletes all of its notifications, read and unread, and the other account keeps one read and one unread
  (`72636dd`). The migration changes no deletion code: the read state is a column of the deleted row.
- Command: `python -m pytest -q -m integration notification/tests/integration/test_event_service_database.py` (7
  passed). The worker test that checks that no log line has the account id
  (`test_fr_acc_05_account_deletion_through_the_queue`) runs in the full suite (5.1).
- Exit code: 0
- Verdict: PASS

### 4.1 Documentation

- Claim: `docs/notification.md` has the three operations in the Passenger API table and a "Read state" section:
  unread on delivery, marking once, `up_to` capped at now and held notifications, the backfill's `read_at`, and
  the rollback. The `notifications` row of the data table says that only `read_at` can change (`bb0ed13`).
- Command: `grep -c` finds `unread-count` 2 times, `read_at` 10 times and `up_to` 5 times.
- Exit code: 0
- Verdict: PASS

### 5.1 Full validation and compose smoke

- Claim: CI's checks pass on `bb0ed13`. In the compose topology, a change published through the broker to a
  subscribed passenger is unread and counted. Reading up to its `delivered_at` sets `read_at` and the count to 0,
  and marking it again by id keeps that `read_at`.
- Commands and results, on `bb0ed13` (`origin/main` is still `410ebcb`, so nothing needed merging):
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `openspec validate --all --strict`: 15 passed, exit 0.
  - `docker compose --env-file .env.example config`: exit 0.
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF` at `origin/main` (`410ebcb`) and the private containers: 1947 passed, 1 skipped,
    exit 0, in 14 min 29 s. The skip is core's `test_event_routing.py:290`, which needs
    `RABBITMQ_TEST_COMPOSE_PROJECT`. Line coverage of `notification/api_support.py`,
    `notification/notifications/api.py`, `repository.py`, `service.py` and `notification/subscriptions/api.py`
    is 100%.
  - An earlier run of the same suite, without coverage, took 1 h 19 min and ended with 1940 passed, 1 skipped and
    8 errors. All 8 were `ConnectionTimeout` in `test_time_windows_schema.py`, a file this change does not touch.
    The Mac had gone to sleep during the run (`pmset` log, 11:01 to 11:25), and Docker did not answer for some
    minutes after it woke. That file then passed on its own (11 passed), and the full run above was made under
    `caffeinate -i`.
- Compose smoke (`zsh smoke-164.zsh` in the session scratchpad). It ran as a separate project, `-p
  metro-smoke-164`, with an env file from `infra/dev_keys.py` in the scratchpad and the local RabbitMQ cookie
  override, on `bb0ed13`:
  1. `notification-migrate` exited 0. The app role has `UPDATE` on `read_at` but not on the table, and
     `notifications_account_unread_idx` exists. `notification-worker` and `core-worker` were healthy. A passenger
     registered (201) and logged in through core, subscribed to a line through notification (201), and had
     `{"unread":0}`.
  2. `core.trip.delayed` for a trip of that line was built from the contract's example and published with
     core's `EventPublisher` from `core-worker`'s container. The worker logged `accepted, 1 notification`. The
     count was `{"unread":1}`, and the list had the notification with `delivered_at`
     `2026-12-10T12:33:08.299772Z` and `read_at` `null`.
  3. `POST /api/v1/notifications/read` with that `delivered_at` as `up_to` answered `200 {"unread":0}`.
  4. The count was `{"unread":0}`, and the notification had `read_at` `2026-12-10T12:33:08.519274Z`. `POST
     .../{id}/read` answered `200` with the same `read_at`. `up_to` `2026-10-25T01:30:00`, a local time, answered
     `400 VALIDATION_ERROR`.
  5. The 31 log lines of core, core-worker, notification and notification-worker contain no access token, no
     password and no URL with a password. Notification's logs do not contain the passenger's account id.
     `down -v` removed the project's containers and volumes, and the env file was deleted.
- Exit code: 0
- Verdict: PASS

### 5.2 Review

- Claim: this file has one entry per task, with the command run, its exit code and a verdict, and the mutation
  checks of the migration (2.1) and of the SQL guards (3.3).
- Command: `openspec validate add-notification-read-state --strict`.
- Exit code: 0
- Verdict: PASS

### Review follow-ups (PR #172, after the archive)

- Claim: after the automated review of `c4556ad` on #172, requested by the web owner:
  - "Unread notification count" has its own unauthorized scenario, "Count without a passenger token" (`401` and
    `403`, as the shared authentication requirement says). It is in the main spec and in this change's archived
    delta, so both read the same. `test_nfr_sec_01_every_notification_route_requires_passenger_token` already
    covers the count's route with no token, an expired token, a wrong audience and a staff token.
  - The "Event worker" section of `docs/notification.md` says to run exactly one `notification-worker`, and why
    "read up to" relies on it (design, Risks, "A late commit with an earlier delivered_at").
  - Not changed: the subject of `72636dd` has 73 characters, one over the limit. The squash-merge replaces it
    with the PR title (68), so the history is not rewritten.
  - The web owner is asked on #172 to confirm that #162 sends `delivered_at` back as received, without
    re-formatting it through `Date`.
- Command: `openspec validate --all --strict` (14 passed) and `python -m pytest -q
  notification/tests/test_notification_api.py -k passenger_token` (5 passed).
- Exit code: 0
- Verdict: PASS

## Summary

| Claim | Verdict |
|---|---|
| Contract for the read state, before any code (1.1) | PASS |
| Column, check, column grant, backfill, index and rollback (2.1) | PASS |
| `read_at` in the history, in UTC (3.1) | PASS |
| Shared body check and UTC instant parser (3.2) | PASS |
| Mark one, mark up to, unread count, retries and races (3.3) | PASS |
| Read state deleted with the account (3.4) | PASS |
| Documentation (4.1) | PASS |
| Full validation and compose smoke (5.1) | PASS |
| Review (5.2) | PASS |
| Review follow-ups on #172: count's unauthorized scenario, one-worker note | PASS |
| Web badge (#162) | DEFERRED |

## Deferred

| Claim | Why it could not run | Follow-up |
|---|---|---|
| Web badge and marking read when the list opens | Web is the web owner's code, and this change only adds the API and its contract. | #162, the web shell redesign, consumes `getUnreadNotificationCount`, the marks and `read_at`. |
