# Review: add-password-change

Evidence was gathered on branch `feat/add-password-change` by running each command below in the agent
session. `PY` is the project virtualenv's interpreter (`.venv/bin/python` in the main checkout); pytest reads
`pyproject.toml` from this worktree, so the code under test is this branch's.

## Task evidence

### 1.1 Contract

- **Claim:** `changeOwnPassword` is declared as `x-implemented`, bearer-protected for any role, with `204`,
  `400 VALIDATION_ERROR`, `401 AUTHENTICATION_REQUIRED`, `422 CURRENT_PASSWORD_INCORRECT` and
  `503 DEPENDENCY_UNAVAILABLE`. `PasswordChange` enforces 1–200 / 12–200 characters, both fields required,
  no extra field. The description says earlier tokens stay valid until they expire.
- **Command:** `PY -m pytest tests/test_contracts.py::test_fr_acc_03_change_own_password_contract tests/test_contracts.py::test_fr_acc_05_delete_own_account_contract_declares_forbidden -rA`
- **Exit code:** 0 (2 passed)
- **Verdict:** PASS
- **Command:** `PY -m pytest tests/test_contracts.py -q` (document validity, shared error shape, `401` on every
  `/accounts/me*` operation)
- **Exit code:** 0 (278 passed)
- **Verdict:** PASS

### 2.1 Repository and exception

- **Claim:** `CurrentPasswordIncorrect`, `find_password_hash` and the compare-and-set
  `replace_password_hash` exist on `AccountRepository` and the `AccountStore` protocol, and lint clean.
- **Command:** `PY -m ruff check core/accounts core/tests/test_account_api.py tests/test_contracts.py`
- **Exit code:** 0
- **Verdict:** PASS. The SQL's behaviour against PostgreSQL (one winner under concurrency, deleted
  accounts untouched) is evidenced by the integration tests of 3.1.

### 2.2 Service

- **Claim:** `change_password` swaps only the caller's hash; a wrong current password (empty, blank, near
  miss, wrong case, another account's password) raises `CurrentPasswordIncorrect` and changes nothing; a
  lost compare-and-set raises `CurrentPasswordIncorrect`; a missing or deleted account raises `AccountGone`.
- **Command:** `PY -m pytest core/tests/test_account_api.py -k change_password -rA`
- **Exit code:** 0 (8 passed: `test_fr_acc_03_change_password_service_swaps_hash`,
  `test_fr_acc_03_change_password_wrong_current_unchanged` ×5,
  `test_fr_acc_03_change_password_lost_race_is_incorrect`,
  `test_fr_acc_03_change_password_missing_or_deleted_account_gone`)
- **Verdict:** PASS

### 2.3 Handler

- **Claim:** with core's database unreachable, an invalid body (11 or 201 characters, missing
  `current_password`, non-string value, empty body, extra field) answers `400 VALIDATION_ERROR`, a missing,
  malformed or non-Bearer token answers `401 AUTHENTICATION_REQUIRED`, and a valid request answers
  `503 DEPENDENCY_UNAVAILABLE`. Every body validates against the contract response schema.
- **Command:** `PY -m pytest core/tests/test_account_api.py -rA -k change_password`
- **Exit code:** 0 (18 passed, including the 8 service tests of 2.2)
- **Verdict:** PASS
- **Command:** `PY -m pytest core/tests/test_account_api.py -q` and
  `PY -m ruff check core/accounts core/tests/test_account_api.py tests/test_contracts.py`
- **Exit code:** 0 (43 passed; lint clean)
- **Verdict:** PASS

### 3.1 Integration tests (real PostgreSQL 17)

- **Claim:** the eight new integration tests pass against a migrated core database with the application
  role.
- **Command:** `make test-integration TEST_PG_CONTAINER=pw-test-pg TEST_MQ_CONTAINER=pw-test-mq TEST_PG_PORT=51432 TEST_MQ_PORT=51672 TEST_MQ_MANAGEMENT_PORT=51673`
  (unique names and free ports, so no other session's containers are touched)
- **Exit code:** 0 (672 passed, 1 skipped, in 11 min). The progress output does not name tests, so the file
  was rerun on its own:
- **Command:** `TEST_POSTGRES_URL=postgresql://postgres:postgres@127.0.0.1:51432/postgres PY -m pytest core/tests/integration/test_accounts.py -m integration -rA`
  on a fresh `postgres:17-alpine` container
- **Exit code:** 0 (35 passed, all eight new tests named PASSED)
- **Verdict:** PASS
- **Claim:** the concurrency test is not flaky, and it fails when the compare-and-set guard is missing.
- **Command:** the same command with `-k concurrent_password_changes`, 5 times; then 3 times with
  `AND password_hash = %s` temporarily removed from `replace_password_hash`; then the guard restored and
  the whole file run again.
- **Exit code:** 0 ×5 with the guard; 1 ×3 without it (`assert [204, 204] == [204, 422]`); 0 after the
  restore (35 passed). `git diff` confirms the guard is back.
- **Verdict:** PASS

### 4.1 Verification

| Check | Command | Exit code | Verdict |
| --- | --- | --- | --- |
| Lint | `make lint` (ruff and the web build) | 0 | PASS |
| Unit and contract tests | `make test` | 0 (1220 passed) | PASS |
| Integration suite | see 3.1 | 0 (672 passed, 1 skipped) | PASS |
| Change validation, local CLI 1.16.0 | `openspec validate add-password-change --strict` | 0 | PASS |
| All specs and changes, CI CLI 2.3.0 | `npx -y @fission-ai/openspec@latest validate --all --strict` | 0 (15 passed, includes `change/add-password-change`) | PASS |
| #92 records that this endpoint should share the login limiter | `gh issue comment 92 --body-file …` (approved by the user before posting) | 0 ([comment](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/92#issuecomment-7584433419)) | PASS |

## Spec scenarios (requirement "Own password change")

| Scenario | Evidence | Verdict |
| --- | --- | --- |
| Passenger changes their password | `test_fr_acc_03_passenger_changes_password_new_signs_in_old_refused` (204 with empty body, new signs in, old gets `401 INVALID_CREDENTIALS`, only this account's hash changed) | PASS |
| Staff changes their password | `test_fr_acc_04_staff_changes_password` (204, new password signs in, `GET /accounts/me` gives role `staff`) | PASS |
| Wrong current password | `test_fr_acc_03_wrong_current_password_same_error_unchanged` (blank, near miss, another account's password: `422 CURRENT_PASSWORD_INCORRECT`, one message, row unchanged, old password signs in, token still works); unit `test_fr_acc_03_change_password_wrong_current_unchanged` ×5 | PASS |
| New password breaks the rules or the body is invalid | unit `test_fr_acc_03_change_password_invalid_body_rejected_before_database` ×6 (database unreachable, so no read or write can have happened); contract `test_fr_acc_03_change_own_password_contract` | PASS |
| Missing or invalid token | unit `test_fr_acc_03_change_password_no_token_unauthenticated` ×3 (no header, malformed, Basic; database unreachable, so no check or write ran); expired token on this endpoint in `test_fr_acc_02_earlier_token_valid_until_expiry_after_password_change` (row unchanged); a forged token is rejected by the shared verifier every `require_auth()` route uses, `tests/test_auth.py::test_nfr_sec_01_token_signed_with_other_key_rejected` (in `make test`) | PASS |
| Token of a deleted account | `test_fr_acc_03_deleted_account_token_cannot_change_password` (401, hash still NULL); unit `test_fr_acc_03_change_password_missing_or_deleted_account_gone` | PASS |
| Earlier tokens stay valid until they expire | `test_fr_acc_02_earlier_token_valid_until_expiry_after_password_change` (injected clock: 200 at +60 s, 401 at iat+1801 s) | PASS |
| Concurrent password changes | `test_fr_acc_03_concurrent_password_changes_one_wins` (one 204, one `422`, only the winner's password signs in; fails without the guard, see 3.1); unit `test_fr_acc_03_change_password_lost_race_is_incorrect` | PASS |
| Repeated request after a success | `test_fr_acc_03_repeated_password_change_incorrect` | PASS |
| Database down during a password change: `503 DEPENDENCY_UNAVAILABLE` | unit `test_fr_acc_03_change_password_database_down_dependency_unavailable` | PASS |
| Database down: the old password still signs in once the database is back | No test makes the database fail between the read and the compare-and-set. The unit test fails at connect, so nothing can be written, and a failure inside the transaction rolls it back (`core/database.py` uses `with connection:`). | DEFERRED. Reason: argued from the code, not measured. Follow-up: if the reviewer wants direct evidence, add an integration test that ends the backend connection (`pg_terminate_backend`) during the request and then logs in with the old password. |
| Passwords never in logs or responses | `test_nfr_sec_06_password_change_secrets_not_in_logs_or_responses` (both passwords of each request, old and new hash absent from captured log lines and both bodies; both TD-006 lines present with the account id) | PASS |

## Notes for the reviewer

- `log()` in `core/accounts/api.py` now takes an account id instead of an `Account`, so the handler and the
  422 error handler can log `g.principal.account_id`. The registration call site was updated; behaviour is
  the same.
- The integration log-capture setup moved into a `captured_logs()` context manager shared by both
  NFR-SEC-06 log tests.
- One extra unit test beyond the task list: `test_fr_acc_03_change_password_missing_or_deleted_account_gone`
  covers the `AccountGone` branch named in task 2.2.
