# Review: add-notification-history

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-07): macOS, Python 3.11.15 in the venv used for `add-subscriptions-and-preferences`
(installed with `uv pip install -r core/requirements.txt -r notification/requirements.txt pytest-cov
typeguard`, as the CI backend job does). Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran
against `postgres:17-alpine` on `127.0.0.1:55432` and `rabbitmq:4-alpine` on `127.0.0.1:55672`, the containers
and ports of `make test-integration`. Under OrbStack RabbitMQ needs its Erlang cookie passed with
`RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS` and `RABBITMQ_CTL_ERL_ARGS`, so the containers were started by hand and the
Makefile's pytest command was run with `TEST_POSTGRES_URL`, `TEST_RABBITMQ_URL` and `CI=true`. Planning
artifacts were approved by the notification owner (JSimoes04) before apply. The branch starts from
`feat/add-subscriptions-and-preferences` at `44769d0`.

Baseline before any code change: `python -m pytest -q -m "not integration"`: 270 passed, exit 0; the
integration suite: 89 passed, exit 0.

## Evidence

### 1.1 Shared request helpers

- Claim: `RequestInvalid`, `parse_uuid` (with `UUID_PATTERN`), `database_url` and `utc` live once, in
  `notification/api_support.py`. `notification/subscriptions/api.py` and `service.py` import them, and
  subscriptions behave as before.
- Command: `python -m pytest -q notification/tests` (57 passed, 31 integration tests skipped without a
  database), `python -m ruff check notification`, then the integration suite against PostgreSQL 17 (89 passed,
  including every subscription endpoint test).
- Exit code: 0, 0, 0
- Verdict: PASS

### 2.1 Migration `004_notifications`

- Claim: `004_notifications` creates `notifications` with the columns, `CHECK` rules, `UNIQUE (account_id,
  event_id)` and keyset index of design.md (Data), and revokes `UPDATE` from `notification_app`. The application
  role can insert, read and delete, but any `UPDATE` fails with `InsufficientPrivilege` and leaves the row as it
  was. A second notification for the same account and core event fails with `UniqueViolation`; the same event
  for another account, or another event for the same account, is stored. Unknown event types, change types that
  never notify (`core.trip.scheduled`, `core.line.created`, `core.account.deleted`) and snapshots that are not
  JSON objects are rejected; all 16 notifying change types are accepted. The previous release (migrations 001 to
  003) keeps its schema and still writes subscriptions and preferences. The generic migration tests (empty
  database, not reapplied, failed migration, concurrent runs, no schema rights for the application role,
  rollback then apply) pass for notification with `notifications` in `EXPECTED_TABLES`.
- Command: `python -m pytest -q -m integration notification/tests/integration/test_notifications_schema.py
  tests/integration/test_migrations.py` (33 passed), with `test_fr_not_03_database_rejects_second_notification_for_same_event`,
  `test_fr_his_01_application_role_cannot_update_notifications`,
  `test_fr_his_01_application_role_can_insert_read_and_delete_notifications`,
  `test_fr_not_06_database_rejects_unknown_event_or_change_type` (8 cases),
  `test_fr_not_06_database_accepts_every_notifying_change_type`,
  `test_fr_not_06_new_notification_has_random_id_and_utc_instants` and
  `test_nfr_dep_08_previous_release_tables_unchanged_by_004`. Then `python -m ruff check shared core ticketing
  notification tests testsupport conftest.py infra`.
- Exit code: 0, 0
- Independent check (NFR-TST-09): two deliberate mutations of the migration, each restored afterwards (`cmp`
  against a copy). Without the `REVOKE UPDATE`, `test_fr_his_01_application_role_cannot_update_notifications`
  failed (DID NOT RAISE `InsufficientPrivilege`). With the unique constraint replaced by `CHECK (true)`,
  `test_fr_not_03_database_rejects_second_notification_for_same_event` failed (DID NOT RAISE
  `UniqueViolation`). Each time the other 13 schema tests passed.
- Rework: the first commit of this task was made while ruff still reported six over-long lines, because the
  lint command and the commit were chained with `;` instead of `&&`. The lines were wrapped, ruff and the tests
  were re-run, and the local commit was amended before anything was pushed.
- Verdict: PASS

### 3.1 Contract

- Claim: `contracts/openapi/notification-v1.yaml` describes `listNotifications` (`cursor`, `limit` 1 to 100
  default 20, `NotificationPage`) and `getNotification` (`Notification`), both with `bearerAuth [passenger]` and
  the shared error responses, including the new `NOTIFICATION_NOT_FOUND`. `Notification.snapshot` is tied to
  `change_type` by a `oneOf` of five pairs that `$ref` core's data schemas; nothing is copied. Examples: a trip
  delay (core's `core.trip.delayed` example), a disruption diversion (core's `core.disruption.registered`
  example) and a delayed trip of service day 2026-10-24 with a stop at `24:35`. `contracts/README.md` lists
  FEAT-NOT-06.
- Command: `python -m pytest -q tests/test_contracts.py` (148 passed): the document validates as OpenAPI 3.1,
  every `$ref` resolves, every example validates, every `/api/v1/` operation (now 8) requires `[passenger]` and
  declares `401 AUTHENTICATION_REQUIRED` and `403 FORBIDDEN`, every error uses the shared shape. New:
  `test_nfr_com_03_notification_example_snapshots_match_core_schemas` (each example snapshot validates against
  the `data` schema of its change type's event contract), `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts`
  (the `oneOf` maps each change type to its event's data schema; the change types are exactly the events routed
  to notification minus `core.stop.created`, `core.line.created` and `core.account.deleted`) and
  `test_nfr_mnt_02_notification_change_types_match_database` (`ChangeType` equals the `CHECK` list of
  migration 004). Then ruff.
- Exit code: 0, 0
- Independent check (NFR-TST-09): swapping the line and stop snapshot references made
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` fail; dropping `core.stop.deactivated`
  from the migration's `CHECK` made `test_nfr_mnt_02_notification_change_types_match_database` fail. Both files
  were restored (`cmp`).
- Deviation from the task text: the trip running past midnight is the example of the `Notification` schema; the
  list example uses core's own `core.trip.delayed` example, a daytime trip, so that it reads as a typical page.
- Verdict: PASS

### 4.1 Service and repository

- Claim: `NotificationService.list_page` asks the store for `limit + 1` rows and returns at most `limit`, with a
  `next_cursor` only when more remain; following the cursors returns every notification once, newest first,
  also when several share one delivery instant (ordered by id). `get` raises `NotificationNotFound` for an
  unknown id and for another account's id. A notification is exactly `notification_id`, `event_type`,
  `change_type`, `occurred_at`, `delivered_at` and `snapshot`, with no text, and its instants are UTC with a `Z`
  suffix whatever offset the database returns. The cursor is unpadded base64url JSON `{"v": 1, "d", "n"}`; the
  decoder refuses anything else (padding, foreign characters, more than 256 characters, other shapes or
  versions including `true`, instants without a zone, ids that are not canonical UUIDs, extra fields, bytes
  that are not JSON). The `next_cursor` in the contract example decodes to its last item and re-encodes to the
  same string. `NotificationRepository` holds only the two read queries (keyset condition
  `(delivered_at, id) < (...)` and the read by id and account); it is exercised against PostgreSQL in 4.3.
- Command: `python -m pytest -q notification/tests/test_notification_service.py` (24 passed), with
  `test_fr_not_06_next_cursor_only_when_more_notifications_remain`, `test_fr_not_06_cursor_round_trip_keeps_position`,
  `test_fr_not_06_cursor_not_issued_by_notification_is_invalid` (16 cases),
  `test_fr_not_06_missing_or_foreign_notification_raises_not_found`, `test_nfr_dat_03_instants_returned_in_utc_with_z`,
  `test_fr_not_06_empty_history_has_no_next_cursor`, `test_fr_not_06_same_delivery_instant_is_ordered_by_id_without_gaps`,
  `test_fr_not_06_notification_shape_carries_no_text` and
  `test_fr_not_06_contract_example_cursor_is_one_notification_issues`. Then ruff.
- Exit code: 0, 0
- Independent check (NFR-TST-09): with `len(rows) >= limit` instead of `>`,
  `test_fr_not_06_next_cursor_only_when_more_notifications_remain` failed; without the integer check on the
  cursor version, the `"v": true` case of `test_fr_not_06_cursor_not_issued_by_notification_is_invalid` failed.
  The file was restored (`cmp`).
- Verdict: PASS

### 4.2 Endpoints

- Claim: `GET /api/v1/notifications` and `GET /api/v1/notifications/{notification_id}` are registered in
  `create_app`. Both verify the token first: no token, an expired token or a wrong audience answer
  `401 AUTHENTICATION_REQUIRED` with `WWW-Authenticate: Bearer`, a staff token `403 FORBIDDEN`, and malformed
  parameters without a token are still `401`. Then `limit` (decimal 1 to 100 without sign or leading zero,
  default 20), `cursor` and the id (canonical lower-case UUID) are validated, answering `400 VALIDATION_ERROR`
  before the database is opened (the test database is unreachable, so any answer other than `503` was decided
  without it). Valid parameters, including `limit=1`, `limit=100`, a valid cursor and an unknown parameter, reach
  the database, which answers `503 DEPENDENCY_UNAVAILABLE` with the request's correlation id. Every response
  validates against `notification-v1.yaml`. The implemented routes of the whole app equal the documented
  operations. `send`, `assert_error` and `UNREACHABLE` moved from `test_subscription_api.py` to
  `testsupport/notification_api.py`, used by both API test files.
- Command: `python -m pytest -q notification/tests/test_notification_api.py
  notification/tests/test_subscription_api.py` (76 passed: 27 new), with
  `test_nfr_sec_01_every_notification_route_requires_passenger_token`, `test_nfr_sec_01_token_is_checked_before_parameters`,
  `test_fr_not_06_malformed_limit_cursor_or_id_returns_400` (12 cases), `test_fr_not_06_malformed_notification_id_returns_400`
  (4 cases), `test_fr_not_06_valid_parameters_reach_the_database` (6 cases),
  `test_nfr_com_05_notification_history_database_unavailable_returns_503` and the existing
  `test_nfr_com_03_implemented_routes_match_contract`. Then `python -m pytest -q -m "not integration"` (329
  passed) and ruff.
- Exit code: 0, 0, 0
- Independent check (NFR-TST-09): without `@require_role` on `getNotification`, two tests failed (the token test
  for that route and the token-before-parameters test); with a limit pattern that accepts `0` and leading zeros,
  the `limit=0` and `limit=020` cases failed. The file was restored (`cmp`).
- Defect found and fixed in this task: from the contract commit (3.1) until this one,
  `test_nfr_com_03_implemented_routes_match_contract` failed, because the contract documented two operations that
  were not served yet. Task 3.1 ran only `tests/test_contracts.py`, so the failure showed up when the full unit
  suite ran before 4.2 (`1 failed, 301 passed`). Nothing was pushed in between, and the PR is squash-merged, so
  `main` never has that state. Lesson for later changes: run the full unit suite after a contract task.
- Verdict: PASS

### 4.3 Acceptance tests against PostgreSQL

- Claim: against a real migrated database reached with the application role, with core not running: a passenger
  lists only their own notifications, newest first (insertion order differs from delivery order); 45
  notifications, five of them sharing one delivery instant, come in pages of 20, 20 and 5 with every
  notification exactly once and in `(delivered_at, id)` descending order; the default page holds 20; a
  notification delivered after the first page was read never appears on the following pages, which hold
  exactly the older notifications, and it heads a new first page; an empty history is
  `{"items": [], "next_cursor": null}`; one notification reads back exactly as stored (event type, change type,
  core's `occurred_at`, `delivered_at`, and core's disruption snapshot with its `description`); another
  passenger's id answers `404 NOTIFICATION_NOT_FOUND` with the same message as an unknown id; a later
  cancellation of the same trip adds a notification and leaves the earlier one identical; with database
  sessions in `Europe/Lisbon`, the two notifications delivered at 01:30 local time on 2026-10-25 come back as
  `01:30:00Z` then `00:30:00Z`; a trip snapshot of service day 2026-10-24 with a stop at `24:35` reads back
  unchanged. Every documented status of both operations (200, 400, 401, 403, 404, 503) was produced and
  validated against `notification-v1.yaml`.
- Command: `python -m pytest -q -m integration notification/tests/integration/test_notification_endpoints.py`
  (11 passed), with `test_fr_not_06_list_returns_only_own_notifications_newest_first`,
  `test_fr_not_06_paging_returns_every_notification_once`, `test_fr_not_06_default_page_has_twenty_notifications`,
  `test_fr_not_06_notification_delivered_while_paging_is_not_repeated`, `test_fr_not_06_empty_history`,
  `test_fr_not_06_read_one_notification_with_delivered_at`, `test_nfr_sec_01_other_passengers_notification_returns_404`,
  `test_fr_his_01_later_change_keeps_earlier_notification`,
  `test_nfr_dat_03_notifications_across_dst_change_ordered_by_instant`,
  `test_nfr_dat_03_trip_past_midnight_snapshot_unchanged` and
  `test_nfr_com_03_notification_endpoints_match_contract`. Then ruff.
- Exit code: 0, 0
- Independent check (NFR-TST-09): with the keyset condition `<=` instead of `<`, the paging test (`[20, 20, 7]`)
  and the delivered-while-paging test failed; reading by id without the account condition made the
  foreign-id test (`200 == 404`) and the contract test fail; formatting instants without converting them to UTC
  made the DST test fail (`+01:00` instead of `Z`). Each file was restored (`cmp`).
- Verdict: PASS

### 4.4 Documentation

- Claim: `docs/notification.md` states that the history API is implemented and empty until delivery (#44)
  exists, adds both endpoints with their error codes, the paging rules (order, `limit`, opaque cursor, no
  repeats while paging), a Notifications section (in-app delivery, every field, `delivered_at` as the delivery
  status, no text, the 16 change types with their snapshot schemas, the coupling to core's schemas), the
  `notifications` row of the data table (uniqueness, never updated, kept until the account is deleted, no time
  limit), and that account deletion also deletes notifications (#42).
- Command: a Python check that every `/api/v1/` operation of `notification-v1.yaml` appears as `METHOD path` in
  the document and that `processed_events`, `subscriptions`, `notification_preferences` and `notifications` each
  have a row in its data table (`missing: []`).
- Exit code: 0
- Verdict: PASS

### 5.1 Full validation and compose smoke check

- Claim: the CI gates pass on the branch, and the built notification image migrates its database to `004` and
  serves the history with real RS256 tokens.
- Commands and results:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `python -m pytest -q -m "not integration"`: 329 passed, exit 0.
  - `python -m pytest -q -m integration` with `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL` (the Makefile's
    command, see the session environment): 114 passed, exit 0.
  - CI's command, `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 443
    passed, exit 0. Line coverage: `notification/notifications/api.py`, `repository.py`, `service.py` and
    `notification/api_support.py` 100%; subscriptions still 100%; total 99%.
  - `openspec validate --all --strict`: 5 passed, 0 failed, exit 0.
  - `docker compose --env-file .env.example config`: exit 0.
  - Compose smoke in a separate project (`-p claude-notif-smoke`), with an env file written by
    `python infra/dev_keys.py` into the session scratchpad and the local RabbitMQ cookie override:
    `up -d --build notification` exited 0; `notification-migrate` exited 0 and `_yoyo_migration` lists
    `001_foundation` to `004_notifications`; `/health` ready; `GET /api/v1/notifications` without a token
    `401 AUTHENTICATION_REQUIRED`. `scratchpad/smoke_history.py` then signed tokens with the env file's private
    key: empty history `200 {"items": [], "next_cursor": null}`; a row inserted through `psql` as
    `notification_app` (the role delivery will use) with core's `core.trip.delayed` example; the same core event
    again refused by `notifications_account_event_key`; `UPDATE` as `notification_app` refused (`permission
    denied for table notifications`); list `200` with that one notification, its snapshot equal to the event's
    data and `delivered_at` in UTC with `Z`; read by id `200`; another passenger `404 NOTIFICATION_NOT_FOUND`;
    staff `403 FORBIDDEN`; `limit=0` `400 VALIDATION_ERROR`. Script exit 0. The notification logs contain no
    token fragment (`eyJ`: 0). `down -v` removed the project; the env file with the key pair was deleted.
- Exit code: 0 for every command above.
- Verdict: PASS

### 5.2 Review summary

Deferred claims:

| Claim | Why it is deferred | Follow-up |
|---|---|---|
| End to end: a core change reaches the passenger's history through the broker | Nothing writes notifications yet. Matching (#43) needs the ADR on line, stop and trip relations, and delivery (#44) builds on it and on the consumer (#42). | #44 inserts into `notifications` and adds the end-to-end test from a core event to `GET /api/v1/notifications`. |
| An account's notifications are deleted on `core.account.deleted` (ADR-007) | Needs the event consumer. The table already allows the application role to delete. | #42, together with subscriptions and preferences. |
| `add-subscriptions-and-preferences` is on `main` | PR #81 is open; #80 merged on 2026-12-07. This branch starts from #81's branch. | Merge #81, then merge `main` into this branch, without a rebase, and re-run CI before merging. |
| `make test-integration` itself | Under OrbStack RabbitMQ needs its Erlang cookie passed as an argument, which the Makefile does not do; the same pytest command ran against equivalent containers. | This PR's CI job on Linux runs the integration suite. |

Verdicts: 1.1 PASS, 2.1 PASS, 3.1 PASS, 4.1 PASS, 4.2 PASS, 4.3 PASS, 4.4 PASS, 5.1 PASS, and in the updates
below 6.1 PASS, 6.2 PASS, 6.3 PASS, 7.1 PASS, 7.2 PASS. The deferred claims above have follow-ups.

Defects and rework during apply:

- Lint failure committed by chaining with `;` (2.1). Fixed and amended before any push.
- Interim test failure between the contract commit and the endpoints commit (4.2). Recorded there; fixed by
  4.2.
- A token test meant to use another key used the cached test signer, so it would have tested nothing (4.2). It
  was replaced by a wrong-audience token before it ran; other keys stay covered by `tests/test_platform_auth.py`.
- A leftover line in an acceptance test (4.3) was removed before the first run.

Requirements delivered: FR-NOT-06, FR-HIS-01 (notification's own data), FR-NOT-03 (database guarantee only),
NFR-SEC-01, NFR-SEC-08, NFR-COM-03, NFR-COM-05, NFR-DAT-01, NFR-DAT-03, NFR-DEP-08.

Validation of this record: `openspec validate add-notification-history --strict` (exit 0) with every task in
`tasks.md` marked done.

## Update after merging `main` (2026-12-07)

- `adopt-in-app-notifications` (#80) is on `main`, recorded as ADR-007, because ADR-006 went to production
  deployment (#78) first. Every reference in this change's files (migration `004_notifications.sql`, its schema
  test, `notification-v1.yaml`, `docs/notification.md` and the planning and review artifacts) now says ADR-007.
  The deferred claim about #80 is closed. #81 is still open, so that half of the claim stays deferred.
- `main` reached this branch through #81's branch, which merged `main` first. Both are merges, not rebases, so
  the published history is unchanged. The conflicts were `EXPECTED_TABLES` in
  `tests/integration/test_migrations.py`, where the ticketing tables were kept exactly as on `main` (#76) and
  `notifications` was added to the notification set, and the account-deletion sentence in
  `docs/notification.md`. Afterwards the branch differs from #81's branch only in this change's files.
- Re-validation on the merged branch, with core, notification and ticketing requirements installed and the
  same PostgreSQL 17 and RabbitMQ containers: `python -m ruff check shared core ticketing notification tests
  testsupport conftest.py infra` exit 0; `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing
  --cov=notification` 477 passed (119 integration), exit 0, with `notification/notifications/` and
  `notification/api_support.py` still at 100% line coverage; `openspec validate --all --strict` 7 passed,
  exit 0; `docker compose --env-file .env.example config` exit 0. Verdict: PASS.
- The merge brought #78's compose changes (database and broker passwords from the env file, images tagged with
  `GIT_COMMIT`), so the compose smoke of 5.1 was run again on `e5ce61d`, the same way: `notification-migrate`
  exited 0 with `001_foundation` to `004_notifications` applied; image `metroisjustabus/notification:e5ce61d`;
  `/health` ready; no token `401`; `scratchpad/smoke_history.py` exit 0 (empty history `200`, a row inserted as
  `notification_app` listed and read with core's snapshot, the same event again and an `UPDATE` refused,
  another passenger `404`, staff `403`, `limit=0` `400`); no token fragment in the logs. `down -v` removed the
  project and the env file was deleted. Verdict: PASS.

## Update after merging #81's branch again (2026-12-07)

- `main` gained #85 (ticket type management), which conflicted with #81 in the CI install line. #81 resolved it
  and also corrected its planning documents after the core owner's review. #81's branch (`625cec6`) was merged
  into this one, without a rebase and without conflicts. `EXPECTED_TABLES` has the ticketing tables exactly as
  on `main` plus the four notification tables, and the install line covers core, ticketing and notification.
  Afterwards the branch differs from `main` only in the files of #81 and this change.
- Re-validation on the merged branch, against new PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 505 passed (131
    integration), exit 0;
  - `openspec validate --all --strict`: 7 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  #85 changed neither the compose file nor the notification image, so the compose smoke of 5.1 was not run
  again. Verdict: PASS.

## Update after merging #81's branch with core's auth module (2026-12-07)

- #83 merged into `main` with core's `shared/platform_common/auth.py`, and #81 adopted it: it merged `main`,
  kept core's module and moved its routes to `require_auth("passenger")` (#81's TD-008 and review.md). #81's
  branch (`f62e91f`) was merged into this one, without a rebase. The only conflict was the import block of
  `notification/tests/test_subscription_api.py`: this change had moved the request helpers to
  `testsupport/notification_api.py`, and #81 had added `NOW_AT`, and the resolution keeps both. `notification/app.py`
  merged without a conflict: it builds the `TokenVerifier` at startup and registers both blueprints.
- This change's own code follows (task group 6): `listNotifications` and `getNotification` use
  `require_auth("passenger")` and `g.principal.account_id`, and the history tests pass the injected clock as
  `NOW_AT`. The answers do not change: `401 AUTHENTICATION_REQUIRED`, `403 FORBIDDEN`, as the contract
  documents. `shared/platform_common/auth.py` and `runtime.py` equal `main`.
- End-to-end check with compose, which closes the deferred claim "A token issued by core's login is accepted".
  The check used an isolated project `metro-e2e84`, a key pair from `infra/dev_keys.py` in a temporary env file,
  and `docker compose up --build -d core notification`:
  - `notification-migrate` exited 0, and core's and notification's `/health` were ready. Image
    `metroisjustabus/notification:e2e84`.
  - A passenger registered through core (`201`) and logged in through `POST /api/v1/sessions`.
  - With that token, `GET /api/v1/notifications` answered `200` with `{"items":[],"next_cursor":null}`, and an
    unknown notification id answered `404`. #81's endpoints answered as in #81's check (`200`, `201` stored for
    the account of core's `GET /api/v1/accounts/me`, `200`).
  - With no token, both lists answered `401`, and so did the subscription list with the signature changed.
  - Neither the token nor the password appeared in core's or notification's logs.
  - With the placeholder `JWT_PUBLIC_KEY`, `docker compose run --no-deps notification` exited 1 with
    `ConfigurationError: JWT_PUBLIC_KEY is not a valid PEM public key`, without printing the value.
  - `down -v` removed the project, and the env file was deleted.

  Command: a scratchpad script (`e2e84.zsh`), exit 0. Verdict: PASS.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 585 passed (166
    integration), exit 0, with `notification/notifications/` and `notification/api_support.py` at 100% line
    coverage;
  - `openspec validate --all --strict`: 9 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.


## Update after merging #81's branch with #75 (2026-12-08)

- #81's branch merged `main` again, which gained #75 (durable broker topology), and that branch was merged
  here without a rebase. The merge had no conflicts and changes no file of this change.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management (the local test
  container now runs `rabbitmq:4-management-alpine`, as `make test-integration` does):
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `RABBITMQ_URL` and `RABBITMQ_MANAGEMENT_URL` set as in CI: 592 passed, 1 skipped (169 integration), exit 0.
    The skipped test is #75's broker restart test, which needs a dedicated compose broker; CI skips it too. Line
    coverage stays at 100% in `notification/notifications/`;
  - `openspec validate --all --strict`: 9 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- The end-to-end check with compose (`e2e84.zsh`) ran again, with the env file built from the new
  `.env.example`. Every step passed: core's token accepted by the subscription and history endpoints, `200` with
  an empty history, `404` for an unknown notification, `401` without a token and with a changed signature, no
  token or password in the logs, and exit 1 with the placeholder public key, without printing the value. Exit 0.

  Verdict: PASS.

## Update after merging #81's branch with #99, #102 and #91 (2026-12-08)

- #81's branch merged `main` again, which gained #99, #102 (event contract versioning) and #91. That branch
  was merged here without a rebase and without textual conflicts.
- #102 changed `event_schemas()` in `tests/test_contracts.py` to key the event catalogue by type and version.
  This change's `test_nfr_com_03_notification_example_snapshots_match_core_schemas` and
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` still looked events up by type alone,
  so they failed with a `KeyError`. They now look up version 1 (`NOTIFIED_EVENT_VERSION`), because
  `notification-v1.yaml` stores the data of v1 events, and the set of routed types counts v1 contracts only.
  The tests check the same things as before. Independent check (NFR-TST-09): with the version set to 2, both
  tests failed; without `core.line.created` in the expected set, the second one failed. The file was restored
  from a copy, compared identical, and both passed.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA of the base as CI sets it: 673 passed,
    1 skipped (176 integration), exit 0. Line coverage stays at 100% in `notification/notifications/`;
  - `openspec validate --all --strict`: 8 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- The end-to-end check with compose (`e2e84.zsh`) ran again and every step passed, as before. Exit 0.

  Verdict: PASS.

## Update after the core owner's review of `2b45a0a` (2026-12-08)

The review asked for one change before merge: record the core `event_version` with each notification, or a
decision on how later versions are stored and served. The notification owner chose the column (TD-010). The
review's follow-ups are handled too.

- 7.1, the core event version:
  - `004_notifications` gains `event_version SMALLINT NOT NULL` with `CHECK (event_version >= 1)`.
  - The repository reads the column, and the service returns it.
  - `Notification` in `notification-v1.yaml` requires `event_version`. Each of its five snapshot branches is
    tied to version 1, and the three examples carry `event_version: 1`.
  - `testsupport/notifications.py` stores the version of the event example it uses.
- New and changed tests:
  - `test_nfr_com_08_database_requires_core_event_version`: null, 0 and -1 are rejected.
  - `test_nfr_com_08_notifications_of_two_event_versions_stay_apart`.
  - `test_fr_not_06_read_one_notification_with_delivered_at` expects the event's version.
  - `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` checks each branch's version, and
    the example test looks up the data schema of each example's version.
- Independent check (NFR-TST-09), each mutation restored from a copy afterwards. Restored, the four test
  files had 240 passed.
  - Without `event_version` in the service's response: 3 failed (shape, endpoint and contract validation).
  - Without the `CHECK`: 2 failed (versions 0 and -1).
  - With the line branch of the contract tied to version 2: 1 failed.
- 7.2, the documents:
  - The context and the migration plan in `design.md` now say that #80 merged. The first risk and the
    `tasks.md` assumption say that this branch is updated by merges, not a rebase.
  - TD-003 records the answer to the core owner's question: a `CHECK` on fixed `event_type`/`change_type`
    pairs stays with #43, which owns the mapping.
  - The snapshot-size risk no longer claims "a few kilobytes at most". It gives the contract examples
    (0.2 to 1.2 kB) and an estimate of about 20 kB for a disruption with 500 trips, about 40 bytes per trip
    id. #44 measures real sizes.
  - `contracts/README.md` names, under Versioning, the core data schemas that `notification-v1.yaml` serves,
    and asks for coordination with the notification owner before a breaking change to them.
  - `docs/notification.md` describes `event_version`.
  - The deferred table no longer lists the core-token claim, which 6.2 closed. The merge-order row now has #81
    only.
- #81's branch was merged twice more, without a rebase:
  - Its review fixes: one conflict in `docs/notification.md`, resolved by keeping #81's paragraph about the
    core events that never notify and this change's notification section.
  - The blank-line fix in `notification/tests/test_subscription_api.py` that this review asked for. It is
    fixed in #81, where it started.
- Re-validation, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA of the base: 677 passed, 1 skipped (180
    integration), exit 0. Line coverage stays at 100% in `notification/notifications/`;
  - `openspec validate --all --strict`: 8 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.

## Update after merging `main` with #93 and #81 (2026-12-08)

- `main` was merged here three more times, without a rebase:
  - after #93 (`db04819`): one conflict in `tests/test_contracts.py`, where #81's notification token test sits
    next to #93's new `error_codes` and `response_codes` helpers. The resolution keeps the test and uses #93's
    `error_code`, which replaces the one this branch had;
  - with GitHub's "Update branch" (`cefefd3`), after #103, #109 and #110: no conflict. It changes only
    ticketing, the ticketing contract and the CI and AI review workflows, no file of this change;
  - after #81 merged (`3adcde4`): no file conflicted. This branch and `main` had two merge bases, which GitHub
    reported as a conflict, and the merge leaves `main` as the only one. `add-subscriptions-and-preferences`
    is archived on `main` and its main spec `openspec/specs/subscriptions/spec.md` exists.
- This closes the deferred claim "`add-subscriptions-and-preferences` is on `main`" of 5.2.
- Corrected after the reviews of `3adcde4`: the re-validations after #99, #102 and #91 and after the core
  owner's review said `EVENT_CONTRACT_BASE_REF` was "set to `origin/main`". The compatibility gate refuses that
  value, because it accepts only a full commit SHA. Those runs used `$(git rev-parse origin/main)`, and the two
  entries now say so. `design.md` now records that #81 merged.
- Re-validation at `3adcde4`, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main)`, the full SHA
    `d54a1ca0a5217de10f3a9dd56b8eb12b0430d868`: 846 passed, 1 skipped (267 integration), exit 0. Line
    coverage stays at 100% in `notification/notifications/`;
  - `openspec validate --all --strict`: 9 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- Before the archive, these match what was delivered, and no drift was found:
  - `requirements.md` (FR-NOT-03, FR-NOT-06, FR-HIS-01);
  - `contracts/openapi/notification-v1.yaml` (`/api/v1/notifications` and
    `/api/v1/notifications/{notification_id}`, served by `notification/notifications/api.py`);
  - `docs/notification.md`.

  Verdict: PASS.
