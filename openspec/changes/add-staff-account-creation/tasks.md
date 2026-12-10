# Tasks

The acceptance and failure tests carry the names given below. They live in these files:

- unit tests with fake stores and an injected clock: `core/tests/test_account_api.py`, `core/tests/test_audit_api.py`;
- tests against real PostgreSQL: `core/tests/integration/test_accounts.py`,
  `core/tests/integration/test_audit_endpoints.py`, `core/tests/integration/test_core_schema.py`;
- contract tests: `tests/test_contracts.py`.

No test sleeps or reads the real clock. Run the integration tests with this session's own container names and
ports (`TEST_PG_CONTAINER`, `TEST_MQ_CONTAINER` and their ports overridden), so parallel sessions are not killed.
Work on the branch `feat/add-staff-account-creation`.

## 1. Contract

- [x] 1.1 In `contracts/openapi/core-v1.yaml`, add under `/api/v1/admin/accounts`:
  - `createStaffAccount` (`post`): body `StaffAccountCreation` (`email`, `password` 12 to 200 characters,
    `display_name` 1 to 100, `additionalProperties: false`, no `role`); `201` `Account`; `400`, `401`, `403`,
    `409` `EmailAlreadyRegistered` and `503`;
  - `listStaffAccounts` (`get`): required query `role` with `enum: [staff]`; `200` `StaffAccountList`
    (`{items: Account[]}`); `400`, `401`, `403` and `503`.

  Both take `security: [{bearerAuth: [staff]}]`, `x-implemented: true`, `x-feature: FEAT-CORE-02` and
  `x-consumers: [web]`. Their descriptions say that a passenger is never promoted, that a retry answers `409`, and
  that no password is returned. Add `contract_test`s `test_fr_acc_04_staff_account_operations_staff_only` and
  `test_fr_acc_04_staff_account_creation_has_no_role_field` to `tests/test_contracts.py`. Verify that
  `python -m pytest tests/test_contracts.py` passes, including `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases`.
  (Refs: FR-ACC-04, NFR-SEC-01, NFR-SEC-08, TD-001, TD-002, TD-003, TD-004)
- [x] 1.2 Add `account` to the audit contracts:
  - in `contracts/schemas/audit-entry-v1.schema.json`, add `account` to `entity_type`, and an `allOf` branch for
    `account`: action `created`, snapshot `{account_id, role, created_at}` with `additionalProperties: false`;
  - add an `account` example, since every entity type needs one;
  - in `core-v1.yaml`, add `account` to the `entity_type` enum of `listAuditEntries`, and change "14 staff writes"
    to 15 in its description.

  Extend `test_fr_his_02_audit_read_staff_only_and_paged` and add
  `test_nfr_sec_06_account_audit_snapshot_has_no_email_or_name`. That test checks that a snapshot with `email` or
  `display_name` fails the schema. Verify that `python -m pytest tests/test_contracts.py` passes.
  (Refs: FR-HIS-03, NFR-SEC-06, TD-005)

## 2. Database

- [x] 2.1 Check the next free migration number on `main` and in open PRs (`013` is planned by
  `add-rolling-trip-generation`). Add `core/migrations/014_audit_account_entity.sql`, which declares
  `-- depends: 012_audit_entries` (TD-006) and replaces `audit_entries_entity_type_check` with the six values, and
  its rollback, which restores five values. The rollback raises an exception and changes nothing while an `account`
  entry exists. Add to `test_core_schema.py`:
  - `test_fr_his_03_audit_accepts_account_entity`;
  - `test_fr_his_03_account_entity_migration_rollback_and_reapply`;
  - `test_fr_his_03_account_entity_rollback_refused_while_account_entry_exists`.

  Verify that `make test-integration` passes for `test_core_schema.py`. (Refs: FR-HIS-03, NFR-MNT-02, TD-006)

## 3. Core: create and list staff accounts

- [x] 3.1 In `core/accounts/service.py`, add an optional `audit` recorder, and add `create_staff`, which creates the
  account with role `staff` and records `account`/`created` with the reduced snapshot. Add `list_staff`. In
  `core/accounts/repository.py`, add `list_active(role)`, ordered by `created_at, id`. Add
  `account` to `ENTITY_TYPES` in `core/audit/model.py`. Unit tests in `test_account_api.py`:
  - `test_fr_acc_04_create_staff_sets_role_and_records_audit_entry`;
  - `test_fr_acc_04_create_staff_taken_email_records_nothing`;
  - `test_nfr_sec_06_account_audit_snapshot_holds_no_personal_data`.

  Verify they pass. (Refs: FR-ACC-04, FR-HIS-03, NFR-SEC-06, TD-002, TD-005, TD-007)
- [x] 3.2 In `core/accounts/api.py`, add the handlers `POST` and `GET /api/v1/admin/accounts`, with
  `require_auth(role="staff")`. They reuse `body()`, the `email` and `text` validators and `account_json`, build
  the service with `AuditLog(connection, g.principal.account_id)` in one `connect()`, and log only the ids. `GET`
  rejects a missing or other `role` with `400`. Unit tests in `test_account_api.py`:
  - `test_fr_acc_04_create_staff_invalid_body_rejected_before_database` (11-character password, bad email, empty
    name, missing field, `role`);
  - `test_nfr_sec_01_staff_account_endpoints_reject_passenger_and_anonymous`;
  - `test_fr_acc_04_list_staff_requires_role_staff`;
  - `test_nfr_com_05_staff_account_endpoints_database_down_503`.

  Verify they pass. (Refs: FR-ACC-04, FR-ACC-02, NFR-SEC-01, NFR-SEC-08, NFR-COM-05, TD-001, TD-004, TD-007)
- [x] 3.3 Integration tests against real PostgreSQL in `core/tests/integration/test_accounts.py`. Each response is
  checked against the contract.
  - `test_fr_acc_04_staff_creates_staff_account_that_can_sign_in`: `201`, then a login in another letter case gets
    a token with role `staff`, accepted by a staff endpoint;
  - `test_fr_acc_04_taken_email_conflict_never_promotes_passenger`: a passenger email and a staff email both answer
    `409`, and the passenger's role, hash and name are unchanged;
  - `test_nfr_com_06_retried_staff_creation_answers_conflict`;
  - `test_fr_acc_04_concurrent_staff_creation_and_registration_one_wins`: two threads, one `201` and one `409`;
  - `test_fr_acc_04_list_staff_accounts_oldest_first_without_passengers`;
  - `test_nfr_sec_06_staff_creation_logs_no_secret_or_personal_data`: captured logs hold neither the password,
    hash, token, email nor name, and the line names both ids.

  Verify `make test-integration` passes for `test_accounts.py`. (Refs: FR-ACC-02, FR-ACC-04, NFR-SEC-01,
  NFR-SEC-06, NFR-COM-06, TD-002, TD-003, TD-004)
- [x] 3.4 Audit integration tests in `core/tests/integration/test_audit_endpoints.py`:
  - `test_fr_his_03_staff_account_creation_recorded_without_personal_data`: one entry with `account`, `created`,
    the actor and the correlation id; the snapshot holds exactly the three fields; the read's text has no email or
    name;
  - `test_fr_his_03_rejected_account_creation_records_nothing`;
  - `test_fr_his_03_audit_write_failure_rolls_back_account_creation`: `503`, and no account exists afterwards;
  - `test_fr_his_02_filter_audit_by_account_entity`.

  Verify `make test-integration` passes for `test_audit_endpoints.py`. (Refs: FR-HIS-02, FR-HIS-03, NFR-SEC-06,
  TD-005)

## 4. Documentation and coordination

- [x] 4.1 In `README.md`, next to the bootstrap command, state that the command creates the first staff account,
  and that further ones are created by a signed-in staff member through `POST /api/v1/admin/accounts` (web screen
  #157). State that the initial password is shared out of band and changed once #158 lands. Verify that the
  section reads correctly and that its links resolve. (Refs: FR-ACC-04)
- [x] 4.2 Post on web PR #161, or on issue #157, that `entity_type` gains `account`/`created` and needs the label
  "Staff account created" (and the Portuguese one). Verify by linking the comment in the PR description.
  (Refs: FR-HIS-03, NFR-MNT-02)

## 5. Verification

- [x] 5.1 Run `make lint`, `make test`, `python -m pytest tests/test_contracts.py` and `make test-integration`
  (with this session's container names), and `openspec validate add-staff-account-creation --strict` with the CI
  version of the OpenSpec CLI. On the local Compose stack, create a staff account with a staff token, sign in as
  it, and read its audit entry. Verify that all exit 0 and that the manual check behaves as the specs say.
  (Refs: FR-ACC-02, FR-ACC-04, FR-HIS-03)
- [x] 5.2 Write `openspec/changes/add-staff-account-creation/review.md`. Give each spec scenario a PASS or DEFERRED
  verdict, with the command, the exit code, and a reason and follow-up for each DEFERRED claim. Verify that every
  scenario of both delta specs appears. (Refs: FR-ACC-04, FR-HIS-03, NFR-MNT-02)

## Workflow follow-up

- Decided 2026-12-10: `requirements.md` gets no explicit requirement for staff-created staff accounts
  (design.md, Open Questions).
- Archive as the last commit of the implementation PR, after review, when a human asks.
