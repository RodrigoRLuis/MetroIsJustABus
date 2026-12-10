# Review: add-staff-account-creation

## Scenario verdicts

Every scenario of both delta specs, with the tests that check it. Commands and exit codes are in the
evidence log below: unit and contract tests ran with `make test` and `python -m pytest tests/test_contracts.py`
(task 5.1), integration tests with `make test-integration` on this session's containers (task 5.1).

### accounts: Staff create staff accounts

| Scenario | Tests | Verdict |
|---|---|---|
| Staff create a staff account | `test_fr_acc_04_staff_creates_staff_account_that_can_sign_in`, `test_fr_acc_04_create_staff_sets_role_and_records_audit_entry` | PASS |
| The new staff account signs in | `test_fr_acc_04_staff_creates_staff_account_that_can_sign_in` (login as `RUI@example.org`, `role` `staff`, `sub` the new id, token accepted by `GET /api/v1/admin/accounts`) | PASS |
| Email of a passenger | `test_fr_acc_04_taken_email_conflict_never_promotes_passenger`, `test_fr_acc_04_create_staff_taken_email_records_nothing[passenger]` | PASS |
| Email of a staff account | `test_fr_acc_04_taken_email_conflict_never_promotes_passenger`, `test_fr_acc_04_create_staff_taken_email_records_nothing[staff]` | PASS |
| Retry after a lost response | `test_nfr_com_06_retried_staff_creation_answers_conflict` | PASS |
| Concurrent creations of the same email | `test_fr_acc_04_concurrent_staff_creation_and_registration_one_wins[staff-creation]`, `[registration]` | PASS |
| Invalid body or an attempt to choose the role | `test_fr_acc_04_create_staff_invalid_body_rejected_before_database` (unreachable database, so nothing can be created); `test_fr_his_03_rejected_account_creation_records_nothing` (account count unchanged on a real database) | PASS |
| Passenger or anonymous caller | `test_nfr_sec_01_staff_account_endpoints_reject_passenger_and_anonymous[create]`, `test_fr_his_03_rejected_account_creation_records_nothing` | PASS |
| Database down during creation | `test_nfr_com_05_staff_account_endpoints_database_down_503[create]` | PASS |
| Nothing secret in the logs | `test_nfr_sec_06_staff_creation_logs_no_secret_or_personal_data` | PASS |

### accounts: Staff list staff accounts

| Scenario | Tests | Verdict |
|---|---|---|
| Staff list who has staff access | `test_fr_acc_04_list_staff_accounts_oldest_first_without_passengers` | PASS |
| Missing or other role filter | `test_fr_acc_04_list_staff_requires_role_staff` | PASS |
| Passenger or anonymous caller lists accounts | `test_nfr_sec_01_staff_account_endpoints_reject_passenger_and_anonymous[list]` | PASS |
| Database down during the list | `test_nfr_com_05_staff_account_endpoints_database_down_503[list]` | PASS |

### history-audit: Staff account creation is recorded without personal data

| Scenario | Tests | Verdict |
|---|---|---|
| Staff account creation is recorded | `test_fr_his_03_staff_account_creation_recorded_without_personal_data`, `test_nfr_sec_06_account_audit_snapshot_holds_no_personal_data`, `test_nfr_sec_06_account_audit_snapshot_has_no_email_or_name` | PASS |
| A rejected account creation records nothing | `test_fr_his_03_rejected_account_creation_records_nothing`, `test_fr_acc_04_create_staff_taken_email_records_nothing` | PASS |
| Audit write fails during account creation | `test_fr_his_03_audit_write_failure_rolls_back_account_creation` | PASS |

### history-audit: Audit read filters by account entries

| Scenario | Tests | Verdict |
|---|---|---|
| Staff accounts created by others | `test_fr_his_02_filter_audit_by_account_entity` | PASS |
| Passenger filters account entries | `test_nfr_sec_01_audit_read_forbidden_to_passenger` (query `?entity_type=account`) | PASS |

## Evidence log

Each entry: claim, command, exit code, verdict. Commands ran in this session on the branch
`feat/add-staff-account-creation`, with Python 3 from the project's `.venv`.

### 1.1 Staff account operations in the core contract

- Claim: `createStaffAccount` and `listStaffAccounts` are declared staff-only, implemented, with the 400/401/403/409/503
  cases, a body without `role`, and a required `role=staff` filter; every protected endpoint declares 401/403.
- Command: `python -m pytest tests/test_contracts.py -q`
- Exit code: 0 (279 passed)
- Verdict: PASS

### 1.2 Account entries in the audit contracts

- Claim: `audit-entry-v1` accepts `entity_type` `account` only with action `created` and a snapshot of exactly
  `account_id`, `role`, `created_at`; a snapshot with `email` or `display_name` fails; the audit read's filter enum
  matches the schema and its description counts 15 staff writes.
- Command: `python -m pytest tests/test_contracts.py -q`
- Exit code: 0 (281 passed)
- Verdict: PASS

### 2.1 Migration 014 replaces the entity-type check

- Number check: `origin/main` ends at `012_audit_entries`; `git log --all --remotes -- 'core/migrations/01[3-9]_*'`
  found no migration 013 or later on any pushed branch, and the four open PRs (#160, #161, #163, #165) add none. 013 is
  planned by the unpushed `add-rolling-trip-generation`, so this change takes 014.
- Finding: yoyo 9.0.0 `rollback --revision X` rolls back X and the migrations that declare a dependency on it, and no
  core migration declared one. Without `-- depends: 012_audit_entries`, the existing
  `test_fr_his_03_migration_012_rollback_drops_audit_entries` failed: 012 was rolled back while 014 stayed marked
  applied, so the re-apply produced the five-value check. 014 now declares the dependency.
- Changed test: `test_fr_his_03_audit_entry_type_and_action_checked` used `account` as its rejected entity type; it
  now uses `ticket`, since `account` is valid.
- Claim: the check accepts `account` (as `core_app`); the rollback restores five values and re-applies to the same
  schema; the rollback refuses, changing nothing, while an `account` entry exists.
- Command: `python -m pytest -m integration core/tests/integration/test_core_schema.py -q` against this session's
  containers `sac-test-pg`/`sac-test-mq` (ports 46432/46672/46673)
- Exit code: 0 (65 passed)
- Verdict: PASS

### 3.1 Service: create and list staff accounts

- Claim: `create_staff` inserts role `staff` with an argon2id hash and records `account`/`created` with the actor's
  correlation id and a snapshot of exactly `account_id`, `role`, `created_at`; a taken passenger or staff email
  raises `EmailAlreadyRegistered`, changes no account and records nothing; `list_staff` returns active staff.
- Command: `python -m pytest core/tests/test_account_api.py -q`
- Exit code: 0 (29 passed)
- Verdict: PASS

### 3.2 Handlers: `POST` and `GET /api/v1/admin/accounts`

- Claim: an invalid body (11-character password, bad email, empty or missing name, a `role` field, a non-object) is
  a `400` before the database; both endpoints answer `401` without a valid token and `403` to a passenger before the
  database; `GET` without `role=staff` is a `400`; with the database down both answer `503`. Every response
  validates against `core-v1.yaml`.
- Changed tests: `test_fr_his_02_audit_filters_validated` used `entity_type=account` as an unknown filter; it now
  uses `ticket`. `test_nfr_com_05_valid_audit_read_without_database_503` also runs with `entity_type=account`, and
  `test_nfr_sec_01_audit_read_forbidden_to_passenger` also with `?entity_type=account`.
- Commands: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`;
  `python -m pytest -m "not integration" -q`
- Exit codes: 0 (all checks passed); 0 (1226 passed)
- Verdict: PASS

### 3.3 Staff account endpoints against PostgreSQL

- Claim: a created staff account signs in with another letter case, gets a `staff` token and uses a staff endpoint;
  a passenger's or staff member's email is `409` and leaves both accounts unchanged; a retry is `409` with one
  account; concurrent creation/creation and creation/registration give one `201` and one `409`; the list returns
  active staff oldest first, without passengers or deleted accounts; logs hold no password, hash, token, email or
  name, and the creation line names both ids.
- Command: `python -m pytest -m integration core/tests/integration/test_accounts.py -q` (session containers)
- Exit code: 0 (34 passed)
- Verdict: PASS

### 3.4 Audit of staff account creation against PostgreSQL

- Claim: one `account`/`created` entry with the actor, the correlation id and a three-field snapshot, and the read
  shows no email or name; taken emails, an invalid body, a passenger and an anonymous caller record nothing and
  create nothing; a failing audit insert answers `503` with no account, and the same request then succeeds; the
  `entity_type=account` filter returns only the account entry.
- Command: `python -m pytest -m integration core/tests/integration/test_audit_endpoints.py -q` (session containers)
- Exit code: 0 (32 passed)
- Verdict: PASS

### 4.1 README

- Claim: the README says the bootstrap command creates the first staff account and further ones are created through
  `POST /api/v1/admin/accounts` (web screen #157), with the initial password shared out of band and changed once
  #158 lands; the audit trail section now counts 15 operations, names the reduced account snapshot and the
  `account` filter. Links: issues #157 and #158 exist (`gh issue view`), and the `#audit-trail` anchor exists.
- Verdict: PASS

### 4.2 Coordination with the web audit trail screen

- Claim: the owner of web PR #161 is told that `entity_type` gains `account`/`created`, with the reduced snapshot,
  and that the screen needs the label "Staff account created" (pt "Conta de staff criada") and a fallback for an
  unknown type. Reading #161's diff found the concrete break: `AuditItem` calls `t(ENTITY_KEY[entry.entity_type])`
  and `ENTITY_KEY` has no `account` key, and `useEntitySummary` has no `account` case; the comment names both.
- Command: `gh pr comment 161 --body-file pr161-comment.md` (posted after the human approved the text)
- Exit code: 0. Comment: https://github.com/RodrigoRLuis/MetroIsJustABus/pull/161#issuecomment-7583819278
- Verdict: PASS. The same link goes into the implementation PR description when it is opened.

### 5.1 Verification

A second session repeated every command below; the earlier session's results were the same (1226, 281, 678 passed,
1 skipped).

- `make lint`: exit 0. `make test`: exit 0 (1226 passed, 679 deselected). `python -m pytest tests/test_contracts.py`:
  exit 0 (281 passed). Python 3.12.14 from the main checkout's `.venv`, since the worktree has none.
- `make test-integration TEST_PG_CONTAINER=sac-test-pg TEST_MQ_CONTAINER=sac-test-mq TEST_PG_PORT=46432
  TEST_MQ_PORT=46672 TEST_MQ_MANAGEMENT_PORT=46673`: exit 0 (678 passed, 1 skipped, 13 min 50 s).
- `npx -y @fission-ai/openspec@latest validate add-staff-account-creation --strict` and `validate --all --strict`
  with CLI 2.3.0 (CI's version; local is 1.16.0): exit 0, 15 of 15 items valid.
- Manual check on the local Compose stack. Core and its database were run under their own project name, so stacks
  of other sessions were left alone: `GIT_COMMIT=sac-manual docker compose -p sac-manual --env-file .env -f
  docker-compose.yml -f <override mapping core to 127.0.0.1:18100> up --build -d --wait core`. Migrations through
  014 applied on start. A throwaway script (not committed) drove these steps, with random passwords that were never
  printed:
  - the README's bootstrap command (`run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD core python -m
    core.accounts.bootstrap_staff`): exit 0, "Staff account created.";
  - login as the bootstrap staff account: `200`;
  - `POST /api/v1/admin/accounts` with `rui@example.org`, display name `Rui`: `201` with `account_id`, `email`,
    `display_name`, `role` `staff` and `created_at`, and no password or hash;
  - login as `RUI@example.org`: `200`; the token's `role` is `staff` and its `sub` is the new account id;
  - `GET /api/v1/admin/accounts?role=staff` with the new account's token: `200`, with the bootstrap account first,
    then Rui; `?role=passenger`: `400 VALIDATION_ERROR`;
  - the same creation again as `Rui@Example.org`: `409 EMAIL_ALREADY_REGISTERED`;
  - `GET /api/v1/admin/audit-entries?entity_type=account`: `200` with one entry (`account`, `created`, entity id
    Rui, the bootstrap account as actor, and the creation request's correlation id), a snapshot of `account_id`,
    `role` and `created_at`, and no email or name in the response;
  - core's logs: the line `Staff account created actor_account_id=<bootstrap id> account_id=<Rui id>`; neither
    password, token, the new email nor the name `Rui` appears.
  The stack, its volume and the `core:sac-manual` image were removed afterwards (`down -v`, `docker rmi`).
- Script slip, not a product defect: the script's first `sub` check compared with `id` rather than `account_id` and
  printed `False`. A direct decode of a fresh token confirmed `sub` equals the new account id.
- Verdict: PASS
