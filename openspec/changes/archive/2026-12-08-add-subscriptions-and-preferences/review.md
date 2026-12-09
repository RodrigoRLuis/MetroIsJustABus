# Review: add-subscriptions-and-preferences

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-06): macOS, Python 3.11.15 in a venv installed with
`uv pip install -r core/requirements.txt -r notification/requirements.txt pytest-cov typeguard`, as the CI
backend job does after task 1.1. Docker 29.8.2 with Compose 5.5.0 (OrbStack) for the integration tests and the
compose smoke check. Planning artifacts were approved by the notification owner (JSimoes04) before apply.

Baseline before any code change: `python -m pytest -q -m "not integration"`: 159 passed, exit 0.

## Evidence

### 1.1 Dependencies and CI install

- Claim: `notification/requirements.txt` pins `PyJWT[crypto]==2.15.1` and `cryptography==51.0.1`; the CI backend
  job installs `notification/requirements.txt` next to `core/requirements.txt`.
- Command: `uv pip install --python venv311/bin/python -r core/requirements.txt -r notification/requirements.txt
  pytest-cov typeguard`, then `python -c "import jwt"`.
- Exit code: 0, 0
- Verdict: PASS

### 1.2 Access-token verification in `platform_common/auth.py`

Superseded after #83 merged: notification now uses core's module. See the last update below.

- Claim: `verify_access_token` accepts only RS256 tokens verified with the configured public key, with all
  required claims, `iss` `core`, `aud` `metroisjustabus`, a known role, a canonical UUID `sub` and an `exp`
  after the injected clock. `require_role` answers `401 AUTHENTICATION_REQUIRED` (with
  `WWW-Authenticate: Bearer`) for a missing, malformed or rejected token and `403 FORBIDDEN` for another role,
  never logs or returns the token, reads the key only when a token must be verified, and turns an unusable
  `JWT_PUBLIC_KEY` into `500 CONFIGURATION_ERROR` while `/health` stays up. `install_runtime` now records the
  component name in `app.config["COMPONENT"]` for these log lines.
- Command: `python -m pytest -q tests/test_platform_auth.py` (28 passed), covering every test named in the task
  plus `test_nfr_sec_01_public_key_with_escaped_newlines_is_accepted` and
  `test_nfr_sec_01_account_comes_from_each_tokens_sub`. Then `python -m pytest -q -m "not integration"`
  (187 passed) to show that the runtime change breaks nothing.
- Independent check (NFR-TST-09): two deliberate mutations of `auth.py`, each restored afterwards. Accepting a
  token at `now == exp` made `test_nfr_sec_01_expired_token_returns_401` and
  `test_nfr_sec_01_token_not_logged_or_returned` fail; turning off the audience check made
  `test_nfr_sec_01_wrong_issuer_audience_or_claims_return_401[aud=another-audience]` fail.
- Exit code: 0 (clean runs); 1 (each mutated run, as intended)
- Verdict: PASS

### 1.3 Database connection with timeouts in `platform_common/db.py`

- Claim: `connect(url, component)` opens one connection with a 2 s connect timeout and a 150 ms statement
  timeout and runs one transaction. Connection failures and statement timeouts become `DependencyUnavailable`
  with a message that names the component and never contains the URL or password. `core/database.py` is
  unchanged.
- Command: `python -m pytest -q tests/test_platform_db.py` (2 passed:
  `test_nfr_com_05_connection_has_connect_and_statement_timeouts`,
  `test_nfr_com_05_unreachable_database_raises_dependency_unavailable`). Against a real PostgreSQL 17:
  `TEST_POSTGRES_URL=... TEST_RABBITMQ_URL=... python -m pytest -q -m integration` (58 passed), which includes
  `tests/integration/test_platform_db.py::test_nfr_com_05_slow_statement_raises_dependency_unavailable`
  (`pg_sleep(2)` is cancelled by the statement timeout) and `test_nfr_com_05_successful_block_commits`, plus
  the whole existing integration suite.
- Exit code: 0, 0
- Verdict: PASS
- Note on the local broker: `make test-integration` starts `rabbitmq:4-alpine`, which on this machine (OrbStack)
  exits with `Error when reading /var/lib/rabbitmq/.erlang.cookie: eacces`, as does `4-management-alpine`.
  The same image starts when the cookie is passed as an argument
  (`RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS="-setcookie ..."` and `RABBITMQ_CTL_ERL_ARGS`). Integration runs in this
  session therefore use the Makefile's command (`python -m pytest -m integration` with `TEST_POSTGRES_URL` and
  `TEST_RABBITMQ_URL`) against `postgres:17-alpine` and that RabbitMQ container. CI runs `make`'s images
  unchanged on Linux.

### 2.1 Migration `003_subscriptions`

- Claim: migration 003 creates `subscriptions` (random UUID ids, `target_type` limited to `line`, `stop`,
  `trip`, `active` default true, UTC timestamps, `UNIQUE (account_id, target_type, target_id)`, index on the
  target) and `notification_preferences` (one row per account; `event_types` only from the four types, without
  NULL or repetition, checked by the immutable function `notification_event_types_valid`). The rollback drops
  them. The existing migration tests now expect both tables, and the previous release's `processed_events`
  and `Inbox` are unchanged.
- Command: `python -m pytest -q notification/tests/integration/test_subscriptions_schema.py
  tests/integration/test_migrations.py` against PostgreSQL 17 (34 passed). It covers
  `test_fr_sub_01_database_rejects_duplicate_subscription`, `test_fr_sub_01_database_rejects_unknown_target_type`,
  `test_fr_sub_03_database_rejects_unknown_or_repeated_event_types`,
  `test_nfr_dep_08_previous_release_tables_unchanged_by_003`, two extra checks
  (`test_fr_sub_01_new_subscription_is_active_with_utc_timestamps`,
  `test_fr_sub_03_database_accepts_known_event_types`), and for notification: apply to an empty database,
  no re-apply, failed migration without partial result, concurrent runs, the application role without DDL
  rights, rollback then apply.
- Independent check (NFR-TST-09): with the repetition rule and the unique constraint removed from a copy of
  migration 003, `test_fr_sub_01_database_rejects_duplicate_subscription` and the two repetition cases of
  `test_fr_sub_03_database_rejects_unknown_or_repeated_event_types` failed (3 failed, 12 passed); the file was
  restored and the run passed again.
- Deviation from the plan: the task named `test_nfr_dep_08_previous_release_serves_health_after_003`. The
  previous release's `/health` does not touch the database, so that test would prove nothing. The test checks
  instead that migrating from 002 to 003 keeps every column, constraint and index of the previous schema, and
  that `Inbox` still works with the application role. tasks.md names the new test.
- Exit code: 0 (clean runs); 1 (mutated run, as intended)
- Verdict: PASS

### 3.1 `notification-v1.yaml` with the six operations

- Claim: `contracts/openapi/notification-v1.yaml` is OpenAPI 3.1.0 and describes `GET`/`POST
  /api/v1/subscriptions`, `PATCH`/`DELETE /api/v1/subscriptions/{subscription_id}` and `GET`/`PUT
  /api/v1/notification-preferences`, with `bearerAuth: [passenger]`, request and response schemas
  (`additionalProperties: false`), the shared `uuid`, `utc_instant` and Error schemas, the error codes
  `VALIDATION_ERROR`, `AUTHENTICATION_REQUIRED`, `FORBIDDEN`, `SUBSCRIPTION_NOT_FOUND`,
  `SUBSCRIPTION_ALREADY_EXISTS`, `SUBSCRIPTION_LIMIT_REACHED` and `DEPENDENCY_UNAVAILABLE`, and examples.
  `contracts/README.md` has its own row for it.
- Command: `python -m pytest -q tests/test_contracts.py` (138 passed). The existing tests validate the document
  with openapi-spec-validator, every `$ref`, and every example against its schema.
- Note: the first run failed with
  `test_nfr_com_03_contract_examples_validate[contracts/openapi/notification-v1.yaml::/components/responses/ValidationError/content/application~1json/example]`.
  The unquoted message in a YAML flow mapping (`message: target_type must be one of line, stop, trip.`) had
  split into extra keys. The message is now quoted. This shows that the example checks cover the new document.
- Exit code: 0 (after the fix); 1 (first run)
- Verdict: PASS

### 3.2 Contract helpers beyond core and notification contract checks

- Claim: `testsupport/contracts.py` takes the OpenAPI document as a parameter (default `core-v1.yaml`, so
  existing callers are unchanged) and exposes `NOTIFICATION_OPENAPI`. `tests/test_contracts.py` checks that
  each of notification's six `/api/v1/` operations requires `bearerAuth: [passenger]` and declares
  `401 AUTHENTICATION_REQUIRED` and `403 FORBIDDEN`, that `/health` and `/version` stay public, and that every
  error response of both documents uses the shared Error schema.
- Command: `python -m pytest -q tests/test_contracts.py core/tests` (164 passed, 36 integration skipped), which
  includes `test_nfr_sec_01_notification_endpoints_require_passenger_token`,
  `test_nfr_com_03_notification_errors_use_shared_shape` and the unchanged core contract and endpoint tests.
- Independent check (NFR-TST-09): with the `403` response removed from `DELETE
  /api/v1/subscriptions/{subscription_id}` in a copy of the contract,
  `test_nfr_sec_01_notification_endpoints_require_passenger_token` failed and named that operation; the file
  was restored (`git diff --quiet` exit 0) and the run passed again (140 passed).
- Exit code: 0 (clean runs); 1 (mutated run, as intended)
- Verdict: PASS

### 4.1 Service and repository

- Claim: `SubscriptionService` applies the rules without HTTP or SQL. Defaults are all four event types when
  nothing is stored. An empty list is kept. Event types are stored in canonical order. Subscribe takes the
  account lock, counts, and raises `SubscriptionLimitReached` at 100 subscriptions, or
  `SubscriptionAlreadyExists` when the target is already subscribed (so a retry of the 100th subscribe is
  still a duplicate). Pause, resume and remove raise `SubscriptionNotFound` for a missing id or another
  account's id. Instants are returned in UTC with `Z`. `SubscriptionRepository` holds only SQL: advisory
  transaction lock per account, insert with `UniqueViolation` mapped to `SubscriptionAlreadyExists`, list
  `created_at DESC, id`, update and delete scoped by account, and a preferences upsert in one statement.
- Command: `python -m pytest -q notification/tests/test_subscription_service.py` (7 passed), covering
  `test_fr_sub_03_passenger_without_preferences_gets_all_event_types`,
  `test_fr_sub_01_limit_reached_raises_subscription_limit_reached`,
  `test_fr_sub_02_missing_or_foreign_subscription_raises_not_found` and four further rule tests;
  `python -m ruff check notification` exit 0. The repository's SQL is exercised against PostgreSQL by the
  acceptance tests of 4.3.
- Exit code: 0
- Verdict: PASS

### 4.2 Handlers and app wiring

- Claim: `notification/subscriptions/api.py` serves the six operations. Every route verifies the passenger
  token first (`require_role("passenger")`), then validates every input: canonical lower-case UUIDs, the
  exact set of body fields, the target type, a boolean `active`, and event types that are known and not
  repeated. Only then does it open the database. Errors map to `400 VALIDATION_ERROR`,
  `404 SUBSCRIPTION_NOT_FOUND`, `409 SUBSCRIPTION_ALREADY_EXISTS`, `422 SUBSCRIPTION_LIMIT_REACHED` and
  `503 DEPENDENCY_UNAVAILABLE`, with no URL or password in the answer. `create_app` takes the database URL,
  public key and clock as arguments. `testsupport/tokens.py` signs test tokens with a generated key pair.
- Command: `python -m pytest -q notification/tests/test_subscription_api.py` (49 passed), covering
  `test_nfr_sec_01_every_subscription_route_requires_passenger_token` (6 operations: no token, expired token,
  staff, and a malformed body without a token is still 401), `test_fr_sub_01_malformed_subscription_returns_400`
  (15 bodies), `test_fr_sub_01_body_that_is_not_json_returns_400`, `test_fr_sub_02_malformed_update_returns_400`
  (10 cases), `test_fr_sub_03_malformed_preferences_returns_400` (10 bodies, including a `channels` field),
  `test_nfr_com_05_notification_database_unavailable_returns_503` (6 operations) and
  `test_nfr_com_03_implemented_routes_match_contract`. Every error body is validated against
  `notification-v1.yaml`. Then the full gate as in CI: `python -m ruff check shared core ticketing notification
  tests testsupport conftest.py infra` (exit 0) and `python -m pytest -q -m "not integration"` (270 passed).
- Independent check (NFR-TST-09): removing `@require_role` from `DELETE` failed the `delete` case of
  `test_nfr_sec_01_every_subscription_route_requires_passenger_token`; removing the boolean check of `active`
  failed three cases of `test_fr_sub_02_malformed_update_returns_400`. The file was restored (`cmp` exit 0) and
  49 passed again.
- Deviation from the proposal: `notification/Dockerfile` had to change. It started `notification/app.py` as a
  script with `PYTHONPATH=/app/shared:/app/notification`, which cannot import the package
  `notification.subscriptions`. It now runs `python -m notification.app` with `PYTHONPATH=/app/shared:/app`,
  like `core/Dockerfile`. proposal.md (Impact) is updated. The container start is verified in 5.1.
- Exit code: 0 (clean runs); 1 (each mutated run, as intended)
- Verdict: PASS

### 4.3 Acceptance tests against a real database

- Claim: against a fresh migrated notification database, reached with `notification_app` and with core not
  running, a passenger subscribes to a line, a stop and a trip. A repeated subscribe answers 409 and leaves
  one row. Eight concurrent identical subscribes store one row (one 201, seven 409). Six concurrent subscribes
  to different targets at 98 subscriptions stop at exactly 100 (two 201, four 422). Two passengers can follow
  the same trip. At 100 the next subscribe is 422, while a retry of the last one is 409. A malformed request
  stores nothing. The list holds only one's own subscriptions, newest first. Pause and resume change `active`
  and move `updated_at` forward. Removal deletes the row, and a repeated removal is 404. Another passenger's
  id answers the same 404 as a missing id and changes nothing. Preferences default to all four types, can be
  replaced or emptied, keep one row under a repeated `PUT`, are unchanged by a rejected `PUT`, and are
  independent per passenger. Every status of every operation (200, 201, 204, 400, 401, 403, 404, 409, 422,
  503) validates against `notification-v1.yaml`.
- Command: `TEST_POSTGRES_URL=... python -m pytest -q notification/tests/integration/test_subscription_endpoints.py`
  (16 passed). These are the 13 tests named in the task plus `test_fr_sub_01_concurrent_subscriptions_never_pass_limit`,
  `test_fr_sub_01_malformed_subscription_stores_nothing` and
  `test_fr_sub_03_malformed_preferences_leave_stored_unchanged`, which cover spec scenarios (limit under
  concurrency, "nothing is stored", "stored preferences are unchanged") that the task list did not name. The
  two concurrency tests passed 5 runs out of 5.
- Independent check (NFR-TST-09), on copies of `repository.py`, each restored (`cmp` exit 0, then 16 passed):
  without the advisory lock, `test_fr_sub_01_concurrent_subscriptions_never_pass_limit` failed in 3 runs out of 3;
  with `DELETE` not scoped to the account, `test_fr_sub_02_other_passengers_subscription_returns_404` and
  `test_nfr_com_03_subscription_endpoints_match_contract` failed; listing oldest first failed
  `test_fr_sub_02_list_returns_only_own_subscriptions_newest_first`.
- Spec scenario "Token accepted without core": no test starts core or configures a core URL. Every integration
  test above serves passengers with tokens verified only through the configured public key.
- Exit code: 0 (clean runs); 1 (each mutated run, as intended)
- Verdict: PASS

### 4.4 `docs/notification.md`

- Claim: `docs/notification.md` documents the six operations with their success and error codes, the rules
  clients rely on, the four event types and their intended mapping (TD-003), the lifecycle and retention of
  `processed_events`, `subscriptions` and `notification_preferences` (NFR-DAT-01), the configuration including
  `JWT_PUBLIC_KEY`, and how to run the tests.
- Command: a shell loop that `grep -qF`s each of the six operations, both tables, `JWT_PUBLIC_KEY`,
  `schedule_change` and all seven error codes in the document (missing=0).
- Exit code: 0
- Verdict: PASS

### 5.1 Full validation and compose smoke check

- Claim: the CI gates pass on the branch, and the built notification image migrates its database and serves
  the new endpoints with real RS256 tokens.
- Commands and results:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `python -m pytest -q -m "not integration"`: 270 passed, exit 0.
  - `python -m pytest -q -m integration` with `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL` (the Makefile's
    command, see the broker note under 1.3): 89 passed, exit 0.
  - CI's command, `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 359
    passed, exit 0. Line coverage: `notification/subscriptions/api.py`, `repository.py` and `service.py` 100%,
    `platform_common/auth.py` 99%, total 98%.
  - `openspec validate --all --strict`: 4 passed, 0 failed, exit 0.
  - `docker compose --env-file .env.example config`: exit 0.
  - Compose smoke, in a separate project (`-p claude-notif-smoke`) so that no developer volume is touched,
    with an env file written by `python infra/dev_keys.py` into the session scratchpad and a local override
    that passes the Erlang cookie to RabbitMQ: `up -d --build notification`. `notification-migrate` exited 0
    and `_yoyo_migration` lists `001_foundation`, `002_application_privileges`, `003_subscriptions`.
    `GET :8002/health` answered `{"component":"notification","status":"ready"}`, and
    `GET :8002/api/v1/subscriptions` without a token answered `401 AUTHENTICATION_REQUIRED`. A script signing
    tokens with the env file's private key then got, in order: subscribe 201, same subscribe 409, list 200,
    default preferences 200 (all four), `PUT` preferences 200, staff 403, pause 200, another passenger's delete
    404, delete 204, delete again 404 (exit 0). The container logs are JSON lines and contain no token (`grep
    -c eyJ` = 0). Then `down -v` removed the smoke project.
- Exit code: 0 for every command above
- Verdict: PASS
- Observation outside this change: Werkzeug's access-log lines carry `"component":"unknown"`, because
  `platform_common.runtime.configure_logging` sets the component only through `extra`. This was already the
  case before this change and holds for every backend; it is reported here, not fixed.

### Deferred claims

| Claim | Why deferred | Follow-up |
|---|---|---|
| Subscriptions and preferences removed on `core.account.deleted` (ADR-007) | Needs the event consumer, which this change does not build. | #42 (FEAT-NOT-03). |
| `make test-integration` itself on this machine | Its RabbitMQ container exits with an `.erlang.cookie` eacces error under OrbStack (see 1.3). The same command ran against equivalent containers. | CI runs `make`'s images unchanged on Linux; the PR's CI run is the evidence. |

## Summary

| Task | Verdict |
|---|---|
| 1.1 Dependencies and CI install | PASS |
| 1.2 Token verification | PASS, superseded by 6.1 |
| 1.3 Database connection with timeouts | PASS |
| 2.1 Migration 003 | PASS |
| 3.1 Contract | PASS |
| 3.2 Contract helpers and checks | PASS |
| 4.1 Service and repository | PASS |
| 4.2 Handlers and app wiring | PASS |
| 4.3 Acceptance tests | PASS |
| 4.4 Documentation | PASS |
| 5.1 Full validation and compose smoke | PASS |
| 6.1 Core's token verification (#83) | PASS |
| 6.2 End to end with core's login | PASS |
| 6.3 Documents and full validation | PASS |
| Account-deletion cleanup, local `make test-integration` | DEFERRED (follow-ups above) |

Requirements delivered: FR-SUB-01, FR-SUB-02, FR-SUB-03, NFR-SEC-01, NFR-SEC-08, NFR-COM-03, NFR-COM-05,
NFR-DAT-01, NFR-DEP-08.

## Update after merging `main` (2026-12-07)

- `adopt-in-app-notifications` (#80) is on `main`, recorded as ADR-007, because ADR-006 went to production
  deployment (#78) first. Every reference in this change's files (`notification-v1.yaml`,
  `docs/notification.md` and the planning and review artifacts) now says ADR-007. `requirements.md` on `main`
  has FR-SUB-03 without channels, so the deferred claim "FR-SUB-03 wording without channels" is closed.
- `main` was merged into this branch (no rebase, so the published history is unchanged). The only conflict was
  `EXPECTED_TABLES` in `tests/integration/test_migrations.py`: the ticketing tables were kept exactly as on
  `main` (#76) and the notification tables of this change were added. Afterwards the branch differs from `main`
  only in this change's files.
- Re-validation on the merged branch, with core, notification and ticketing requirements installed and the
  same PostgreSQL 17 and RabbitMQ containers: `python -m ruff check shared core ticketing notification tests
  testsupport conftest.py infra` exit 0; `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing
  --cov=notification` 393 passed, exit 0; `openspec validate --all --strict` 6 passed, exit 0;
  `docker compose --env-file .env.example config` exit 0. Verdict: PASS.

## Update after the core owner's review (2026-12-07)

- The review of `ff57639` asked for one change before merge: the planning documents said untrue things about
  core and the merge order. `proposal.md` no longer says that core already issues tokens. It now says that core
  does not issue them yet (#49) and that notification verifies tokens with the configured public key.
  `design.md`'s context says the same. The sentences that still treated `adopt-in-app-notifications` as open
  now say that it merged in #80: `proposal.md`, `design.md` (context, risks and migration plan) and
  `tasks.md` (planning assumption and PR note). The FR-SUB-03 row is gone from the deferred table, and the
  ADR-007 merge is gone from the summary, as the previous update had already closed that claim.
- Only these documents changed. No code, test, contract or configuration changed.
- Validation: `openspec validate add-subscriptions-and-preferences --strict` and `openspec validate --all
  --strict` exit 0. Verdict: PASS.

## Update after merging `main` again (2026-12-07)

- `main` gained #85 (ticket type management) and was merged into this branch again, without a rebase. The only
  conflict was the backend job's install line in `.github/workflows/ci-cd.yml`: #85 added
  `ticketing/requirements.txt` and this change added `notification/requirements.txt`, and the line now
  installs both. The packages that appear in more than one requirements file have the same pins.
  `tests/integration/test_migrations.py` merged without a conflict: the ticketing tables exactly as on `main`,
  plus this change's notification tables. Afterwards the branch differs from `main` only in this change's 33
  files.
- Re-validation on the merged branch, against new PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 421 passed (106
    integration), exit 0;
  - `openspec validate --all --strict`: 6 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.

## Update after #83 merged (2026-12-07)

- #83 (accounts and authentication) merged into `main` with its own `shared/platform_common/auth.py`, so `main`
  and this branch had an add/add conflict in that file. As the core and notification owners agreed in #83,
  `main` was merged again, without a rebase, and the conflict was resolved by keeping core's module. That module
  now also requires a canonical `sub`. This change's `tests/test_platform_auth.py` was removed, because
  `tests/test_auth.py` from `main` covers the module. `shared/platform_common/runtime.py` is back to `main`'s
  version: the `COMPONENT` value it had added was used only by the old module. Afterwards `shared/` differs from
  `main` only in `db.py` (TD-009).
- Notification adopts core's module (tasks 6.1 to 6.3, TD-008 rewritten). `create_app` loads `JWT_PUBLIC_KEY`
  with `load_public_key` and installs a `TokenVerifier` with the injected clock, and the six routes use
  `require_auth("passenger")` and `g.principal.account_id`. One behaviour changes: a missing or placeholder
  `JWT_PUBLIC_KEY` now stops notification at startup, instead of a `500 CONFIGURATION_ERROR` on each request with
  a token. The answers to passengers do not change: `401 AUTHENTICATION_REQUIRED` with
  `WWW-Authenticate: Bearer`, and `403 FORBIDDEN`, as `notification-v1.yaml` documents.
- New tests: `test_nfr_sec_01_missing_or_placeholder_public_key_stops_startup` (missing and placeholder key)
  and `test_nfr_sec_01_token_not_logged_or_returned` (a rejected and an accepted token: neither is in the
  answer or in the logs captured at DEBUG). Independent check (NFR-TST-09): with `create_app` ignoring a bad key,
  both cases of the startup test failed; with a `before_request` that logs the `Authorization` header, the
  logging test failed. `notification/app.py` was restored from a copy, compared identical, and both tests passed
  again.
- End-to-end check with compose. This closes the deferred claim "End-to-end with a token issued by core's
  `POST /api/v1/sessions`". The check used an isolated project `metro-e2e81`, a key pair from
  `infra/dev_keys.py` in a temporary env file, and `docker compose up --build -d core notification`:
  - `notification-migrate` exited 0, and core's and notification's `/health` were ready. Image
    `metroisjustabus/notification:e2e81`.
  - A passenger registered through core (`201`) and logged in through `POST /api/v1/sessions`.
  - With that token, `GET /api/v1/subscriptions` answered `200` with no items, and
    `POST /api/v1/subscriptions` answered `201`. The row in `notification_db` holds the account id of core's
    `GET /api/v1/accounts/me` (one row). `GET /api/v1/notification-preferences` answered `200`.
  - With no token, and with the token's signature changed, the list answered `401`.
  - Neither the token nor the password appeared in core's or notification's logs.
  - `docker compose run --no-deps notification` with `JWT_PUBLIC_KEY=replace-with-rs256-public-key-pem`
    exited 1 with `ConfigurationError: JWT_PUBLIC_KEY is not a valid PEM public key`, without printing the value.
  - `down -v` removed the project, and the env file was deleted.

  Command: a scratchpad script (`e2e81.zsh`), exit 0. Rework: in the first run the script read `account_id` from
  the subscription answer, which the contract does not include, so that one step failed. The second run read the
  stored row from the database instead, and every step passed. Verdict: PASS.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 containers:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 501 passed (141
    integration), exit 0. Line coverage: `notification/subscriptions/api.py` 100%, `platform_common/auth.py`
    98%, `notification/app.py` 96% (the line left is `app.run` under `__main__`);
  - `openspec validate --all --strict`: 8 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.

## Update after merging `main` with #75 (2026-12-08)

- `main` gained #75 (durable broker topology). `main` was merged again, without a rebase, and the merge had no
  conflicts. It changes no file of this change: `notification/`, `shared/`, `testsupport/` and this change's
  documents are as before. `.github/workflows/ci-cd.yml` merged automatically and still installs
  `notification/requirements.txt`.
- Core's topology tests now need a RabbitMQ with the Management API, so the local RabbitMQ test container was
  recreated from `rabbitmq:4-management-alpine` with its Management port, as `make test-integration` now does.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `RABBITMQ_URL` and `RABBITMQ_MANAGEMENT_URL` set as in CI: 508 passed, 1 skipped (144 integration), exit 0.
    The skipped test is #75's broker restart test, which runs only when `RABBITMQ_TEST_COMPOSE_PROJECT` names a
    dedicated compose broker; CI skips it too;
  - `openspec validate --all --strict`: 8 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.
- The end-to-end check with compose (`e2e81.zsh`) ran again on the merged branch, with the env file built from
  the new `.env.example` (which adds `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL`). Every step passed:
  core's token accepted by notification, `401` without a token and with a changed signature, no token or password
  in the logs, and exit 1 with the placeholder public key, without printing the value. Exit 0.

  Verdict: PASS.

## Update after merging `main` with #99, #102 and #91 (2026-12-08)

- `main` gained #99 (archive of the accounts and consultation changes), #102 (event contract versioning) and
  #91 (simulated ticket payment). `main` was merged again, without a rebase.
- The only conflict was `notification/requirements.txt`: #102 added `jsonschema` and `rfc3339-validator`, and
  this branch adds `PyJWT[crypto]` and `cryptography`. Both are kept. `notification/Dockerfile` merged
  automatically: it keeps #102's `COPY contracts /app/contracts` and this change's `PYTHONPATH=/app/shared:/app`
  and `python -m notification.app`. No code of `main` imports from the old `/app/notification` path.
- Re-validation on the merged branch, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`: 588 passed,
    1 skipped and 1 failed (151 integration). The failure was #102's
    `test_nfr_com_08_event_compatibility_gate`, which requires `EVENT_CONTRACT_BASE_REF`; CI sets it to the
    pull request's base. Run again with `EVENT_CONTRACT_BASE_REF` set to `origin/main`, its three gate tests
    passed. Line coverage: `notification/subscriptions/api.py` 100%, `platform_common/auth.py` 98%;
  - `openspec validate --all --strict`: 7 passed, exit 0 (#99 archived two changes);
  - `docker compose --env-file .env.example config`: exit 0;
  - #102's `python tests/smoke_event_contract_images.py`, after building the core, ticketing and notification
    images in an isolated compose project: each image validated `core.trip.cancelled`, exit 0. So the
    notification image with this change's `PYTHONPATH` finds `platform_common` and `/app/contracts`.
- The end-to-end check with compose (`e2e81.zsh`) ran again and every step passed, as before. Exit 0.

  Verdict: PASS.

## Update after the review of `f62e91f` (2026-12-08)

The review asked for two changes before merge and listed four follow-ups. All six are handled here.

- Closed items no longer listed as open:
  - The deferred table and the summary no longer list the end-to-end check with core's token, which the update
    after #83 closed.
  - The summary has rows for 6.1 to 6.3, and 1.2 is marked as superseded by 6.1.
  - Task 5.2 no longer defers the end-to-end check with core's token (#49) or the merge of
    `adopt-in-app-notifications` (#80).
  - In `design.md`, the context line about CI names the core and ticketing requirements, plus notification's from
    task 1.1. The shared-code risk names `connect` in `db.py` as the only addition.
- The PR description describes core's auth module, the current validation figures and this rework.
- Follow-ups:
  - TD-003 and `docs/notification.md` say that `core.trip.scheduled` does not reach notification
    (`contracts/README.md`), because `core.schedule.published` covers it. The count of core event types is now
    20.
  - TD-007 and the risks list say that the wait for the advisory lock counts toward the 150 ms statement
    timeout, so a long wait answers `503`, not `409`.
  - Check: one connection from `platform_common.db.connect` held the account's lock while a second one
    asked for it. The second got `DependencyUnavailable` after 160 ms, caused by `QueryCanceled`. The check was
    a scratchpad script against the PostgreSQL 17 test container, exit 0.
  - `testsupport/tokens.py` takes `ISSUER`, `AUDIENCE` and `TOKEN_LIFETIME_SECONDS` from
    `platform_common.auth`, so notification's test tokens follow core's claims.
- The compose end-to-end check, written as steps that can be repeated without the scratchpad script. #62
  is where it becomes a committed end-to-end test.
  1. `python infra/dev_keys.py <env-file>`, then add `GIT_COMMIT=e2e81` to that file.
  2. `docker compose -p metro-e2e81 --env-file <env-file> up --build -d core notification`.
  3. Wait until `GET :8000/health` and `GET :8002/health` answer.
  4. Check `notification-migrate`'s exit code with `docker inspect`.
  5. Register a passenger with `POST :8000/api/v1/accounts`, using a random email and password.
  6. Log in with `POST :8000/api/v1/sessions` and keep `access_token`.
  7. Read the account id from `GET :8000/api/v1/accounts/me`.
  8. With the token:
     - `GET :8002/api/v1/subscriptions` must answer `200`;
     - `POST :8002/api/v1/subscriptions` with a random line id must answer `201`;
     - `GET :8002/api/v1/notification-preferences` must answer `200`.
  9. Check the stored row:
     `docker compose -p metro-e2e81 exec -T notification-db psql -U notification -d notification_db -tAc
     "SELECT account_id FROM subscriptions WHERE target_id = '<line id>'"` must return the id from step 7, in
     one row.
  10. `GET :8002/api/v1/subscriptions` must answer `401` without a token, and also with the token's last
     character changed.
  11. `docker compose -p metro-e2e81 logs core notification` must contain neither the token nor the password.
  12. `docker compose -p metro-e2e81 run --rm --no-deps -e JWT_PUBLIC_KEY=replace-with-rs256-public-key-pem
     notification` must exit 1 with `ConfigurationError`. Its output must not contain the placeholder.
  13. `docker compose -p metro-e2e81 down -v --remove-orphans`, then delete the env file.
- The review of #84 found one blank line, instead of two, around `PLACEHOLDER_KEY` in
  `notification/tests/test_subscription_api.py`, left by the #83 merge resolution. It is fixed here, at its
  source, after the re-validation below. The change is whitespace only: ruff exits 0 and the file's 52 tests
  pass.
- Re-validation after these changes, against PostgreSQL 17 and RabbitMQ 4 with Management:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0;
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, with
    `EVENT_CONTRACT_BASE_REF` set to `origin/main`: 589 passed, 1 skipped (151 integration), exit 0. Line
    coverage: `notification/subscriptions/` 100%;
  - `openspec validate --all --strict`: 7 passed, exit 0;
  - `docker compose --env-file .env.example config`: exit 0.

  Verdict: PASS.
