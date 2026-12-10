# Tasks

## 1. Contract

- [x] 1.1 In `contracts/openapi/core-v1.yaml`, add `POST /api/v1/accounts/me/password` (operationId `changeOwnPassword`, `x-implemented: true`, `x-feature: FEAT-CORE-02`, bearer auth). Its request schema is `PasswordChange` with required `current_password` (1–200) and `new_password` (12–200) and `additionalProperties: false`. Its responses are `204`, `400 ValidationError`, `401 AuthenticationRequired`, `422 CurrentPasswordIncorrect` (new shared response) and `503 DependencyUnavailable`. Its description says that earlier tokens stay valid until they expire. Add `changeOwnPassword` to `ACCOUNT_OPERATIONS` in `tests/test_contracts.py`. Add `test_fr_acc_03_change_own_password_contract`, which checks the error codes per status, the schema bounds, and that the body rejects an extra field. (Refs: FR-ACC-03, FR-ACC-02, NFR-SEC-08, TD-001, TD-002, TD-005)

## 2. Core

- [x] 2.1 Add `CurrentPasswordIncorrect` to `core/accounts/model.py`. Add `find_password_hash(account_id)` and `replace_password_hash(account_id, expected_hash, new_hash) -> bool` to `AccountRepository` and to the `AccountStore` protocol. The replacement is the compare-and-set `UPDATE ... WHERE id = %s AND password_hash = %s AND deleted_at IS NULL`. (Refs: FR-ACC-03, NFR-SEC-06, TD-003)
- [x] 2.2 Add `AccountService.change_password(account_id, current_password, new_password)`. It raises `AccountGone` for a missing or deleted account, and `CurrentPasswordIncorrect` on a mismatch or when the compare-and-set updates no row. Unit tests in `core/tests/test_account_api.py`: `test_fr_acc_03_change_password_service_swaps_hash`, `test_fr_acc_03_change_password_wrong_current_unchanged` and `test_fr_acc_03_change_password_lost_race_is_incorrect` (a fake store whose compare-and-set returns False). (Refs: FR-ACC-03, NFR-SEC-06, TD-003, TD-004)
- [x] 2.3 Add the handler `POST /api/v1/accounts/me/password` with `require_auth()`, `body()` validation, the `422 CURRENT_PASSWORD_INCORRECT` error handler and TD-006 logging. Unit tests: `test_fr_acc_03_change_password_invalid_body_rejected_before_database` (parametrised: 11 and 201 characters, a missing field, a non-string value, an empty body, an extra field), `test_fr_acc_03_change_password_no_token_unauthenticated` and `test_fr_acc_03_change_password_database_down_dependency_unavailable`. (Refs: FR-ACC-03, NFR-SEC-01, NFR-SEC-08, NFR-COM-05, TD-001, TD-002, TD-006)

## 3. Integration tests (real PostgreSQL)

- [x] 3.1 In `core/tests/integration/test_accounts.py`, add:
  - `test_fr_acc_03_passenger_changes_password_new_signs_in_old_refused`, which also checks that other accounts' hashes are unchanged;
  - `test_fr_acc_04_staff_changes_password`;
  - `test_fr_acc_03_wrong_current_password_same_error_unchanged`;
  - `test_fr_acc_03_deleted_account_token_cannot_change_password`;
  - `test_fr_acc_02_earlier_token_valid_until_expiry_after_password_change`, which uses the injected clock;
  - `test_fr_acc_03_concurrent_password_changes_one_wins`;
  - `test_fr_acc_03_repeated_password_change_incorrect`;
  - `test_nfr_sec_06_password_change_secrets_not_in_logs_or_responses`.

  Run the suite with unique container names and free ports.
  (Refs: FR-ACC-03, FR-ACC-02, FR-ACC-04, NFR-SEC-06, TD-003, TD-004, TD-005, TD-006)

## 4. Verification

- [x] 4.1 Run `make lint`, the unit and contract tests, the core integration suite, `openspec validate add-password-change --strict` with the local CLI, and `npx -y @fission-ai/openspec@latest validate --all --strict`. Write `review.md` with the claim, command, exit code and verdict (PASS or DEFERRED with reason and follow-up) for every spec scenario, and name the CLI versions. Comment on #92 that this endpoint should share the login rate limiter. (Refs: FR-ACC-03, FR-ACC-02, NFR-SEC-01, NFR-SEC-06, NFR-SEC-08)

## 5. PR #167 review follow-ups

- [x] 5.1 In `contracts/openapi/core-v1.yaml`, make the `422` of `changeOwnPassword` an inline response with the named `examples` `CURRENT_PASSWORD_INCORRECT` and `PASSWORD_UNCHANGED`, and remove the shared `CurrentPasswordIncorrect` response if nothing else uses it. In `test_fr_acc_03_change_own_password_contract`, check both codes under `422`. (Refs: FR-ACC-03, NFR-SEC-08, TD-001, TD-002)
- [x] 5.2 Add `PasswordUnchanged` to `core/accounts/model.py`. In `AccountService.change_password`, raise it after `current_password` is verified and before the new password is hashed, when `new_password == current_password`. In the handler, map it to `422 PASSWORD_UNCHANGED` and log `Password change refused account_id=<id>` (TD-006). Unit tests in `core/tests/test_account_api.py`: `test_fr_acc_03_change_password_unchanged_rejected` (the store is never written) and `test_fr_acc_03_change_password_unchanged_wrong_current_is_incorrect`. (Refs: FR-ACC-03, NFR-SEC-06, TD-001, TD-006)
- [x] 5.3 In `core/tests/integration/test_accounts.py`, add:
  - `test_fr_acc_03_new_password_equal_to_current_unchanged`: `422 PASSWORD_UNCHANGED`, row unchanged, the password still signs in, and a wrong current password with an equal new password gets `CURRENT_PASSWORD_INCORRECT`;
  - `test_fr_acc_03_connection_drop_mid_change_old_password_signs_in`, parametrised `before_update` and `after_update`: wrap `AccountRepository.replace_password_hash` so the test's owner connection runs `pg_terminate_backend` on the request's own backend before or after the compare-and-set; assert `503 DEPENDENCY_UNAVAILABLE` matching the contract, the row unchanged, the old password signing in and the new one refused.

  Show that the `after_update` case guards the rollback: with the compare-and-set temporarily committed before the connection is ended, the test fails; then restore. Run with unique container names and free ports.
  (Refs: FR-ACC-03, NFR-COM-05, NFR-SEC-06, TD-001, TD-003)
- [x] 5.4 Rerun `make lint`, the unit and contract tests, the core integration suite, `openspec validate add-password-change --strict` and `npx -y @fission-ai/openspec@latest validate --all --strict`. In `review.md`, add evidence for 5.1 to 5.3, a row for "New password equal to the current one", and turn "Database down: the old password still signs in once the database is back" from DEFERRED to PASS. (Refs: FR-ACC-03, NFR-SEC-06, NFR-SEC-08)

## Workflow follow-up

- Archive as the last commit of the implementation PR, after review.
- #159 (web screen) consumes `changeOwnPassword` and `CURRENT_PASSWORD_INCORRECT`.
