# Tasks

Test names below are the names the acceptance and failure tests carry. Unit tests live in `core/tests/` and
`tests/`, integration tests against real PostgreSQL in `core/tests/integration/`. Tests inject the clock and
generate their own RSA key pair; none sleeps or reads the real clock.

## 1. Prerequisites and decisions

- [x] 1.1 Confirm the FR-ACC-03 edit from issue #73 is on `main`: `grep FR-ACC-03 requirements.md` shows wording
  without notification contact data. If it is not merged, stop and ask before implementing FR-ACC-03.
  (Refs: FR-ACC-03)
- [x] 1.2 Write the ADR on deployment secrets per environment (a throwaway key pair per CI run, the VM's `.env`
  for production), next free number in
  `docs/adr/` (ADR-008: ADR-006 is production deployment (#78) and #80 adds ADR-007), status Proposed; verify the file exists and cites
  NFR-SEC-02, NFR-DEP-02 and TD-010. (Refs: NFR-SEC-02, NFR-DEP-05, TD-010)

## 2. Contracts

- [x] 2.1 In `contracts/openapi/core-v1.yaml`, set `x-implemented: true` on `createSession`, `registerAccount`,
  `getOwnAccount`, `updateOwnAccount` and `deleteOwnAccount`, and add `403` (`#/components/responses/Forbidden`)
  to `deleteOwnAccount` with a description saying staff accounts cannot be deleted this way; verify
  `python -m pytest tests/test_contracts.py` passes. (Refs: FR-ACC-01, FR-ACC-02, FR-ACC-03, FR-ACC-05, TD-006)
- [x] 2.2 Add a contract test that the five operations are marked implemented and that `deleteOwnAccount`
  declares `401`, `403` and `503`; verify `test_fr_acc_05_delete_own_account_contract_declares_forbidden`
  passes. (Refs: FR-ACC-05, NFR-COM-03)

## 3. Dependencies and signing key

- [x] 3.1 Add pinned `PyJWT[crypto]` and `argon2-cffi` to `core/requirements.txt`; verify
  `pip install -r core/requirements.txt && pip check` succeeds in a fresh venv and `docker compose build core`
  succeeds. (Refs: NFR-SEC-01, NFR-SEC-06, TD-001, TD-002)
- [x] 3.2 Load `JWT_PRIVATE_KEY` in `create_app` (TD-009): RSA of at least 2048 bits, multi-line or
  `\n`-escaped PEM, public key derived, `ConfigurationError` naming the variable and never its value. Add a test
  fixture that generates a key pair per session and sets it before `core.app` is imported. Verify
  `test_nfr_sec_02_missing_signing_key_fails_startup`,
  `test_nfr_sec_02_placeholder_signing_key_fails_startup_without_printing_value` and
  `test_nfr_sec_02_valid_signing_key_in_either_pem_form_starts` pass, and the existing core tests still pass.
  (Refs: NFR-SEC-02, NFR-SEC-01, TD-009)

## 4. Shared token check

- [x] 4.1 Add `shared/platform_common/auth.py` with the verifier (RS256 only, required claims, `iss` `core`,
  `aud` `metroisjustabus`, injectable clock) and `require_auth(role=None)` answering `401
  AUTHENTICATION_REQUIRED` before the handler runs. Verify unit tests
  `test_nfr_sec_01_missing_token_rejected_before_handler`, `test_nfr_sec_01_malformed_token_rejected`,
  `test_nfr_sec_01_token_expired_after_1800_seconds_rejected`, `test_nfr_sec_01_token_signed_with_other_key_rejected`,
  `test_nfr_sec_01_alg_none_and_hs256_with_public_key_rejected`, `test_nfr_sec_01_wrong_issuer_or_audience_rejected`
  and `test_nfr_sec_01_expiry_across_dst_change_and_midnight_is_exactly_1800_seconds` pass. Also verify
  ticketing's and notification's test suites pass in a venv without PyJWT, so importing `platform_common`
  does not require it. (Refs: NFR-SEC-01, FR-ACC-02, TD-002, TD-003, TD-005)
- [x] 4.2 Add the role check to `require_auth` and the test-only staff route (TD-008). Verify
  `test_fr_acc_04_passenger_token_on_staff_route_forbidden_handler_not_run`,
  `test_fr_acc_04_staff_token_reaches_handler_with_account_id_and_role`,
  `test_fr_acc_04_no_token_on_staff_route_unauthenticated` and
  `test_fr_acc_04_edited_role_claim_rejected` pass. (Refs: FR-ACC-04, NFR-SEC-01, TD-003, TD-008)
- [x] 4.3 Reject a `sub` that is not in the lower-case hyphenated form of `common-v1.schema.json#/$defs/uuid`
  (PR #83 review). Verify `test_nfr_sec_01_non_canonical_subject_rejected` passes for upper case, no hyphens,
  braces and `urn:uuid:`, and the existing token tests still pass. (Refs: NFR-SEC-01, TD-003)

## 5. Accounts in core

- [x] 5.1 Add password hashing with argon2id and the fixed dummy hash (TD-001, TD-004) in `core/accounts/`.
  Verify `test_nfr_sec_06_password_stored_as_salted_adaptive_hash` passes (hash verifies, differs for the same
  password on two accounts, is argon2id). (Refs: NFR-SEC-06, TD-001)
- [x] 5.2 Implement `POST /api/v1/accounts` (handler validates `AccountRegistration`, service, repository).
  Verify `test_fr_acc_01_passenger_registers` (response validates against `Account`, no hash),
  `test_fr_acc_01_duplicate_email_any_case_conflict`, `test_fr_acc_01_invalid_input_or_role_field_rejected`,
  integration `test_fr_acc_01_concurrent_registrations_one_account` and
  `test_fr_acc_01_database_down_dependency_unavailable` pass. (Refs: FR-ACC-01, NFR-SEC-06, NFR-SEC-08)
- [x] 5.3 Implement `POST /api/v1/sessions` with the token issuer (injected clock, claims per
  `access-token-v1.schema.json`). Verify `test_fr_acc_02_valid_credentials_issue_token` (claims validate against
  the schema, token verifies with the public key, email in any case),
  `test_fr_acc_02_wrong_password_and_unknown_email_same_invalid_credentials` and
  `test_fr_acc_02_database_down_dependency_unavailable` pass. (Refs: FR-ACC-02, NFR-SEC-01, TD-002, TD-004)
- [x] 5.4 Implement `GET` and `PATCH /api/v1/accounts/me` behind `require_auth()`. Verify
  `test_fr_acc_03_read_own_account`, `test_fr_acc_03_change_display_name_other_accounts_unchanged`,
  `test_fr_acc_03_empty_or_immutable_fields_rejected`, `test_fr_acc_03_no_token_unauthenticated` and
  `test_fr_acc_03_deleted_account_token_unauthenticated` pass, with responses validating against `Account`.
  (Refs: FR-ACC-03, NFR-SEC-01, TD-005)
- [x] 5.5 Implement `DELETE /api/v1/accounts/me` as one conditional update plus the outbox event (TD-006).
  Verify `test_fr_acc_05_passenger_deletes_account_one_event` (row anonymised, id kept, event data validates
  against `core.account.deleted-v1.schema.json`), `test_fr_acc_05_deleted_account_cannot_log_in_email_reusable`,
  `test_fr_acc_05_repeated_deletion_no_second_event`, integration
  `test_fr_acc_05_concurrent_deletions_one_event`, `test_fr_acc_05_outbox_failure_rolls_back_deletion`,
  `test_fr_acc_05_staff_cannot_delete_forbidden` and `test_fr_acc_05_no_token_unauthenticated` pass.
  (Refs: FR-ACC-05, NFR-SEC-06, NFR-REL-02, TD-006)
- [x] 5.6 Verify `test_nfr_sec_06_no_password_hash_or_token_in_logs` passes: it captures logs over registration,
  a failed and a successful login and a profile read, and finds none of the secrets. (Refs: NFR-SEC-06,
  NFR-SEC-02)

## 6. First staff account

- [x] 6.1 Add `python -m core.accounts.bootstrap_staff` (TD-007), add `STAFF_BOOTSTRAP_EMAIL` and
  `STAFF_BOOTSTRAP_PASSWORD` placeholders to `.env.example`, and document running it in README. Verify
  integration tests `test_fr_acc_04_bootstrap_creates_staff_that_can_log_in`,
  `test_fr_acc_04_bootstrap_rerun_changes_nothing`, `test_fr_acc_04_bootstrap_refuses_passenger_email` and
  `test_fr_acc_04_bootstrap_missing_variable_fails` pass, and `tests/test_deployment_config.py` still passes.
  (Refs: FR-ACC-04, NFR-SEC-02, TD-007)
- [x] 6.2 Make the bootstrap command refuse a `STAFF_BOOTSTRAP_PASSWORD` starting with `replace-with-` with
  exit 2, naming the variable and never its value (PR #83 review). Verify
  `test_fr_acc_04_bootstrap_placeholder_password_fails` passes (exit 2, no account created, value not in the
  output). (Refs: FR-ACC-04, NFR-SEC-02, TD-007)

## 7. CI deployment with a generated key pair

- [ ] 7.1 In `.github/workflows/ci-cd.yml`, give the deploy job a first step that generates an RSA 2048 key pair
  with `openssl` and exports `JWT_PRIVATE_KEY` and `JWT_PUBLIC_KEY` through `$GITHUB_ENV` without printing them,
  and no `environment` or `secrets` for the keys; extend `tests/test_deployment_config.py` to assert this and
  that no key material is committed. Document where each environment gets its keys and key rotation in
  README. Verify `python -m pytest tests/test_deployment_config.py` passes. (Refs: NFR-SEC-02,
  NFR-DEP-05, TD-010)
- [x] 7.2 Add the smoke step after the health probes: register a passenger with a random email, log in, call
  `GET /api/v1/accounts/me`, fail the job on any non-2xx. Verify the pull request's CI run passes and its log
  shows the three calls succeeding (`gh run view <id> --log`). (Refs: FR-ACC-01, FR-ACC-02, FR-ACC-03,
  NFR-SEC-02, TD-010)
- [x] 7.3 Verify the missing-secret failure: run `docker compose up core` locally with `JWT_PRIVATE_KEY` empty
  and confirm core exits with an error naming `JWT_PRIVATE_KEY` and containing no key material.
  (Refs: NFR-SEC-02, NFR-CI-09, TD-009)

## 8. Integration and review

- [x] 8.1 Run `make lint`, `make test`, `make test-integration` and
  `openspec validate add-accounts-and-authentication --strict`; verify all exit 0. (Refs: NFR-TST-01,
  NFR-TST-02, NFR-TST-05)
- [ ] 8.2 Write `review.md` in this change folder with Claim, Command, Exit code and Verdict (PASS or DEFERRED)
  for each requirement and task. Expected DEFERRED claims, each with a follow-up: login rate limiting
  (NFR-SEC-08, new issue), token checks in ticketing and notification (their features), rejection of deleted
  accounts' tokens outside core (#74), publishing `core.account.deleted` (FEAT-CORE-07 relay).
  (Refs: NFR-MNT-01, NFR-TST-09)

## Workflow follow-up

- The pull request needs approval from the ticketing, notification and infra owners for
  `shared/platform_common/auth.py` and ADR-008, and from a reviewer who is not the author.
- Open the login rate limiting issue (NFR-SEC-08) and link its number in `review.md`: done, issue #92.
- Update issue #49's acceptance criterion on contact data to match #73.
- Archive the change as the last commit of the implementation pull request, after a human asks.
