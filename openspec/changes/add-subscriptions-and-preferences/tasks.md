# Tasks

Assumptions recorded while planning (confirm in review):

- `adopt-in-app-notifications` (ADR-007, FR-SUB-03 without channels) merges before this change (TD-002).
  Confirmed: it merged in #80.
- Core does not issue tokens yet (#49). Tests sign RS256 tokens with a key pair generated inside the test run;
  no key is committed. Since #83 merged, core issues them; see group 6.
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL`
  (`make test-integration` locally, service containers in CI) and `database_factory` for a fresh migrated
  database per test, reached with the application role as in the deployed topology.

## 1. Shared foundations

- [x] 1.1 Pin `PyJWT[crypto]` and `cryptography` in `notification/requirements.txt`, and make the CI backend job
  install `notification/requirements.txt` next to `core/requirements.txt`. Verify: in a Python 3.11 venv,
  `pip install -r core/requirements.txt -r notification/requirements.txt` exits 0 and `python -c "import jwt"`
  exits 0. (Refs: NFR-SEC-01, NFR-CI-01, TD-008)
- [x] 1.2 Add `shared/platform_common/auth.py`: `verify_access_token(token, public_key, now)` and the
  `require_role(role)` decorator per TD-008 (RS256 only, required claims, `iss`, `aud`, `role`, `sub` as UUID,
  expiry against an injected clock, `401 AUTHENTICATION_REQUIRED`, `403 FORBIDDEN`, key read per request, token
  never logged). Verify: `tests/test_platform_auth.py` passes with
  `test_nfr_sec_01_valid_passenger_token_sets_account`, `test_nfr_sec_01_missing_or_malformed_header_returns_401`,
  `test_nfr_sec_01_expired_token_returns_401` (expiry boundary with an injected clock),
  `test_nfr_sec_01_token_signed_with_other_key_returns_401`,
  `test_nfr_sec_01_none_and_hs256_tokens_return_401` (including HS256 signed with the public key),
  `test_nfr_sec_01_wrong_issuer_audience_or_claims_return_401`, `test_nfr_sec_01_staff_token_returns_403`,
  `test_nfr_sec_01_token_not_logged_or_returned` and `test_nfr_sec_01_placeholder_public_key_is_configuration_error`.
  (Refs: NFR-SEC-01, TD-008) Superseded by 6.1: after #83 merged, notification uses core's module instead.
- [x] 1.3 Add `connect(url, component)` and `DependencyUnavailable` to `shared/platform_common/db.py` per TD-009,
  without changing `core/database.py`. Verify: `tests/test_platform_db.py` passes with
  `test_nfr_com_05_connection_has_connect_and_statement_timeouts` and
  `test_nfr_com_05_unreachable_database_raises_dependency_unavailable`. (Refs: NFR-COM-05, TD-009)

## 2. Data

- [x] 2.1 Add `notification/migrations/003_subscriptions.sql` and `003_subscriptions.rollback.sql` with the tables,
  constraints and index of design.md (Data), and add `subscriptions` and `notification_preferences` to
  `EXPECTED_TABLES["notification"]` in `tests/integration/test_migrations.py`. Verify: `make test-integration`
  passes the existing `test_nfr_dep_08_*` and `test_nfr_arc_04_*` cases for notification, plus
  `notification/tests/integration/test_subscriptions_schema.py` with
  `test_fr_sub_01_database_rejects_duplicate_subscription`,
  `test_fr_sub_01_database_rejects_unknown_target_type`,
  `test_fr_sub_03_database_rejects_unknown_or_repeated_event_types` and
  `test_nfr_dep_08_previous_release_tables_unchanged_by_003`. (Refs: FR-SUB-01, FR-SUB-03, NFR-DEP-08,
  NFR-DAT-01, TD-001, TD-006)

## 3. Contract

- [x] 3.1 Rewrite `contracts/openapi/notification-v1.yaml` as OpenAPI 3.1.0 with the six operations, request and
  response schemas, `bearerAuth` with `[passenger]`, the error responses (`VALIDATION_ERROR`,
  `AUTHENTICATION_REQUIRED`, `FORBIDDEN`, `SUBSCRIPTION_NOT_FOUND`, `SUBSCRIPTION_ALREADY_EXISTS`,
  `SUBSCRIPTION_LIMIT_REACHED`, `DEPENDENCY_UNAVAILABLE`) through the shared Error schema, and an example for
  every body; update the notification row of `contracts/README.md`. Verify: `python -m pytest -q
  tests/test_contracts.py` passes, which validates the document and every example. (Refs: NFR-COM-03, FR-SUB-01,
  FR-SUB-02, FR-SUB-03, TD-003, TD-010)
- [x] 3.2 Give `testsupport/contracts.py` an OpenAPI document parameter (default `core-v1.yaml`) and add
  notification checks to `tests/test_contracts.py`. Verify: `test_nfr_sec_01_notification_endpoints_require_passenger_token`
  (every `/api/v1/` operation declares `[passenger]`, `401 AUTHENTICATION_REQUIRED` and `403 FORBIDDEN`) and
  `test_nfr_com_03_notification_errors_use_shared_shape` pass, and the existing core contract tests still pass.
  (Refs: NFR-COM-03, NFR-SEC-01, NFR-TST-04, TD-010)

## 4. Subscriptions and preferences

- [x] 4.1 Add `notification/subscriptions/repository.py` and `service.py` per TD-003, TD-004, TD-006 and TD-007
  (insert with the unique constraint mapped to a duplicate error, advisory lock and limit of 100, list newest
  first, update `active` and `updated_at`, delete by id and account, preferences upsert, defaults when no row).
  Verify: `notification/tests/test_subscription_service.py` passes with
  `test_fr_sub_03_passenger_without_preferences_gets_all_event_types`,
  `test_fr_sub_01_limit_reached_raises_subscription_limit_reached` and
  `test_fr_sub_02_missing_or_foreign_subscription_raises_not_found`. (Refs: FR-SUB-01, FR-SUB-02, FR-SUB-03,
  TD-003, TD-004, TD-006, TD-007)
- [x] 4.2 Add `notification/subscriptions/api.py` and wire it into `create_app` (injectable database URL, public
  key and clock; `DependencyUnavailable` mapped to 503). Every route checks the token first, then validates every
  input. Verify: `notification/tests/test_subscription_api.py` passes without a database, with
  `test_nfr_sec_01_every_subscription_route_requires_passenger_token` (401 without a token and 403 for staff on
  all six operations, with an unreachable database to prove that no data is touched),
  `test_fr_sub_01_malformed_subscription_returns_400`, `test_fr_sub_02_malformed_update_returns_400`,
  `test_fr_sub_03_malformed_preferences_returns_400`,
  `test_nfr_com_05_notification_database_unavailable_returns_503` and
  `test_nfr_com_03_implemented_routes_match_contract`. (Refs: FR-SUB-01, FR-SUB-02, FR-SUB-03, NFR-SEC-01,
  NFR-SEC-08, NFR-COM-05, NFR-COM-03, TD-008, TD-009, TD-010)
- [x] 4.3 Add acceptance tests against a real migrated database in
  `notification/tests/integration/test_subscription_endpoints.py`. Verify: `make test-integration` passes
  `test_fr_sub_01_passenger_subscribes_to_line_stop_and_trip`, `test_fr_sub_01_repeated_subscription_returns_409`,
  `test_fr_sub_01_concurrent_subscriptions_store_one`, `test_fr_sub_01_two_passengers_subscribe_to_same_trip`,
  `test_fr_sub_01_subscription_limit_reached_returns_422`,
  `test_fr_sub_02_list_returns_only_own_subscriptions_newest_first`,
  `test_fr_sub_02_pause_and_resume_subscription`, `test_fr_sub_02_remove_and_repeated_removal`,
  `test_fr_sub_02_other_passengers_subscription_returns_404`,
  `test_fr_sub_03_default_replace_and_empty_preferences`, `test_fr_sub_03_repeated_put_keeps_one_row`,
  `test_fr_sub_03_preferences_independent_per_passenger` and
  `test_nfr_com_03_subscription_endpoints_match_contract` (every status of every operation validates against
  `notification-v1.yaml`). (Refs: FR-SUB-01, FR-SUB-02, FR-SUB-03, NFR-SEC-01, NFR-COM-03, NFR-TST-04, TD-004,
  TD-006, TD-007)
- [x] 4.4 Write `docs/notification.md`: the endpoints and their error codes, the four event types of interest and
  their intended mapping (TD-003), the data lifecycle and retention of `subscriptions` and
  `notification_preferences`, and the `JWT_PUBLIC_KEY` requirement. Verify: every operation in
  `notification-v1.yaml` and every table of migration 003 is named in the document (`grep`). (Refs: NFR-DAT-01,
  NFR-MNT-03, TD-001, TD-003)

## 5. Integration checks

- [x] 5.1 Run the full validation as CI does, plus a compose smoke check. Verify: `python -m ruff check shared
  core ticketing notification tests testsupport conftest.py infra`, `python -m pytest -m "not integration"`,
  `make test-integration`, `openspec validate --all --strict` and `docker compose --env-file .env.example config`
  all exit 0; with the compose topology up, `notification-migrate` exits 0, `GET :8002/health` is ready and
  `GET :8002/api/v1/subscriptions` without a token answers `401 AUTHENTICATION_REQUIRED`. (Refs: NFR-CI-01,
  NFR-TST-02, NFR-DEP-08, NFR-SEC-01)
- [x] 5.2 Write `openspec/changes/add-subscriptions-and-preferences/review.md`: one entry per claim with the
  command, exit code and a PASS or DEFERRED verdict. Mark DEFERRED, with follow-ups: the end-to-end check with a
  token issued by core (#49), the removal on `core.account.deleted` (#42), and the merge of
  `adopt-in-app-notifications`. Verify: `openspec validate add-subscriptions-and-preferences --strict` exits 0.
  (Refs: NFR-MNT-01, NFR-TST-09)

## 6. Core's token verification (#83)

- [x] 6.1 Merge `main` with #83 and resolve the add/add conflict in `shared/platform_common/auth.py` by keeping
  core's module; remove `tests/test_platform_auth.py`; build the `TokenVerifier` in `create_app` with
  `load_public_key` and `install_auth`; move every route to `require_auth("passenger")` and
  `g.principal.account_id` per TD-008. Verify: `notification/tests/test_subscription_api.py` passes with
  `test_nfr_sec_01_missing_or_placeholder_public_key_stops_startup` and
  `test_nfr_sec_01_token_not_logged_or_returned`, `tests/test_auth.py` passes with
  `test_nfr_sec_01_non_canonical_subject_rejected`, and `shared/` differs from `main` only in `db.py`.
  (Refs: NFR-SEC-01, TD-008)
- [x] 6.2 Check end to end with compose: a passenger registered and logged in through core's
  `POST /api/v1/sessions` uses that token on notification's endpoints, and notification exits at startup with
  the placeholder `JWT_PUBLIC_KEY`. Verify: the subscription list answers `200`, a subscription is created for
  the account of core's `GET /api/v1/accounts/me`, no token or a tampered one answers `401`, no token or password
  appears in the logs, and `docker compose run notification` with the placeholder exits non-zero naming the
  variable without its value. (Refs: NFR-SEC-01, FR-SUB-01, TD-008)
- [x] 6.3 Update `design.md` (TD-008), `proposal.md`, `docs/notification.md` and `review.md`, and rerun the full
  validation. Verify: `python -m ruff check shared core ticketing notification tests testsupport conftest.py
  infra`, `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`,
  `openspec validate --all --strict` and `docker compose --env-file .env.example config` exit 0.
  (Refs: NFR-MNT-01, NFR-TST-09, TD-008)

## Workflow follow-up

- Branch `feat/add-subscriptions-and-preferences`. Commits `<type>(notification): ...` (shared code under
  `feat(notification)` as its first user, CI under `ci(infra)`), each with the footer
  `Refs: <IDs>, add-subscriptions-and-preferences/<task>`.
- PR: one approval from a reviewer who is not the author, with green CI. The PR states that
  `adopt-in-app-notifications` merged first (#80), and asks the web owner (#60) to look at the contract.
- Archive the change as the last commit of the PR when a human asks, then close #41.
