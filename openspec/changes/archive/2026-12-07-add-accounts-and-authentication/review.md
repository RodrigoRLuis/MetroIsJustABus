# Review: add-accounts-and-authentication

Evidence for each task and requirement. Every PASS claim comes from a command run in the implementation
session on 2026-12-06, with Python 3.12 and `core/requirements.txt` in `.venv`, PostgreSQL 17 in Docker for the
integration tests and `PATH=.venv/bin:$PATH` for the `make` targets. DEFERRED claims give their reason and
follow-up. The code, tests and this file were drafted by an AI agent (Claude Code). They are evidence for a human
reviewer to check, not proof of correctness (NFR-TST-09).

## Tasks

### 1.1 FR-ACC-03 wording on `main`

- Claim: `main` carries the FR-ACC-03 wording without notification contact data.
- Command: `git fetch origin main && git show origin/main:requirements.md | grep FR-ACC-03`
- Exit code: 0 (2026-12-07, `main` at `fd5bf4b`: `| FR-ACC-03 | Passengers shall be able to manage their
  profile. | Must |`)
- Verdict: PASS
- History: on 2026-12-06 `main` still read "manage their profile and the contact data used for notifications"
  and the new wording was in the open PR #80. The task said to stop and ask; the human decided to implement
  FR-ACC-03 as if #80 were merged, so the profile holds only the display name. #80 was merged on 2026-12-07
  (`afab8c1`) with exactly that wording, so task 5.4 needs no change.

### 1.2 ADR on deployment secrets per environment

- Claim: `docs/adr/008-deployment-secrets.md` exists with status Proposed and cites NFR-SEC-02,
  NFR-DEP-02 and TD-010. It was revised on 2026-12-06 after the human decided that production uses the VM-local
  `.env` of #78 (ADR-006) rather than a GitHub `production` environment, and again on 2026-12-07 after the human
  decided that the development deployment generates a throwaway key pair in each run instead of reading GitHub
  environment secrets. It was first numbered 007 (human decision). On 2026-12-06 #78 merged ADR-006 "Production
  Deployment" to `main`, and #80 was renumbered and merged as ADR-007 "In-App Notifications Only", so this one is
  ADR-008.
- Command: `for id in NFR-SEC-02 NFR-DEP-02 TD-010; do grep -q "$id" docs/adr/008-deployment-secrets.md && echo "$id ok"; done`
- Exit code: 0 (prints `ok` three times)
- Verdict: PASS

### 2.1 Account operations marked implemented, `403` on `deleteOwnAccount`

- Claim: the five operations carry `x-implemented: true`. `deleteOwnAccount` declares `403`
  (`#/components/responses/Forbidden`) with a description saying staff accounts cannot be deleted this way.
  Every contract document and example is still valid.
- Command: `python -m pytest tests/test_contracts.py`
- Exit code: 0 (116 passed)
- Verdict: PASS

### 2.2 Contract test for the account operations

- Claim: `test_fr_acc_05_delete_own_account_contract_declares_forbidden` checks that the five operations are
  implemented and that `deleteOwnAccount` declares `401`, `403` and `503` with their error codes.
- Command: `python -m pytest tests/test_contracts.py`
- Exit code: 0 (116 passed)
- Verdict: PASS

### 3.1 Pinned dependencies

- Claim: `PyJWT[crypto]==2.15.1` and `argon2-cffi==25.1.0` are pinned in `core/requirements.txt`, and so is
  `cryptography==51.0.1`, because core imports it directly to load the key (TD-009). They install cleanly and the
  core image builds.
- Command: `pip install -r core/requirements.txt && pip check` in a fresh Python 3.12 venv; the same install in a
  fresh Python 3.11 venv (the CI version); `docker compose --env-file .env.example build core`
- Exit code: 0 (`No broken requirements found.`), 0, 0
- Verdict: PASS

### 3.2 Signing key loaded and checked in `create_app`

- Claim: core loads `JWT_PRIVATE_KEY` at startup and accepts a multi-line or `\n`-escaped PEM of an RSA key with at
  least 2048 bits. A missing key, the placeholder, a 1024-bit RSA key or an EC key raises a `ConfigurationError`
  that names the variable. The error never contains the value and carries no parser exception. The root
  `conftest.py` generates a key pair per session and sets it before any test imports `core.app`. The existing
  core tests still pass.
- Command: `python -m pytest core/tests/test_signing_key.py core/tests/test_core_health.py core/tests/test_trip_api.py`
- Exit code: 0 (31 passed: `test_nfr_sec_02_missing_signing_key_fails_startup`,
  `test_nfr_sec_02_placeholder_signing_key_fails_startup_without_printing_value`,
  `test_nfr_sec_02_short_or_non_rsa_signing_key_fails_startup`,
  `test_nfr_sec_02_valid_signing_key_in_either_pem_form_starts` and the existing core tests)
- Verdict: PASS

### 4.1 Shared token verifier and `require_auth`

- Claim: `shared/platform_common/auth.py` accepts only RS256 tokens with all six required claims, `iss` `core`,
  `aud` `metroisjustabus`, a UUID `sub`, a known role and an expiry after the injected clock's instant. Anything
  else gets `401 AUTHENTICATION_REQUIRED` before the handler runs. Importing `platform_common` does not need
  PyJWT.
- Command: `python -m pytest tests/test_auth.py -k nfr_sec_01`
- Exit code: 0 (26 passed: `test_nfr_sec_01_missing_token_rejected_before_handler`,
  `test_nfr_sec_01_malformed_token_rejected`, `test_nfr_sec_01_token_expired_after_1800_seconds_rejected`,
  `test_nfr_sec_01_token_signed_with_other_key_rejected`,
  `test_nfr_sec_01_alg_none_and_hs256_with_public_key_rejected` (including HS256 keyed with the public key),
  `test_nfr_sec_01_wrong_issuer_or_audience_rejected` (including missing claims),
  `test_nfr_sec_01_expiry_across_dst_change_and_midnight_is_exactly_1800_seconds` and others)
- Command: in a fresh venv with `ticketing/requirements.txt`, `notification/requirements.txt` and the contract
  tooling (PyYAML, jsonschema, rfc3339-validator, openapi-spec-validator) but no PyJWT, cryptography or argon2:
  `python -m pytest ticketing/tests notification/tests -m "not integration" --ignore=ticketing/tests/integration/test_core_trip_contract.py`,
  then `PYTHONPATH=shared python -c "import platform_common, platform_common.runtime, platform_common.events, platform_common.db, platform_common.inbox"`
- Exit code: 0 (10 passed), 0
- Verdict: PASS
- Note: `test_core_trip_contract.py` is left out because it starts core itself, so it needs core's dependencies by
  design. Even before this change, the ticketing-only requirements could not collect `test_backfill.py`, which
  needs PyYAML, so that suite already needed the contract tooling.

### 4.2 Role check and the test-only staff route

- Claim: `require_auth(role="staff")` answers `403 FORBIDDEN` to a passenger token and `401` without a token, and
  the handler does not run in either case. A staff token reaches the handler with its account id and role. A
  role claim edited without re-signing is rejected with `401`.
- Command: `python -m pytest tests/test_auth.py -k fr_acc_04`
- Exit code: 0 (4 passed: `test_fr_acc_04_passenger_token_on_staff_route_forbidden_handler_not_run`,
  `test_fr_acc_04_staff_token_reaches_handler_with_account_id_and_role`,
  `test_fr_acc_04_no_token_on_staff_route_unauthenticated`, `test_fr_acc_04_edited_role_claim_rejected`)
- Verdict: PASS

### 5.1 argon2id hashing and the dummy hash

- Claim: stored passwords are argon2id hashes that verify against the password and differ between two accounts
  with the same password. The fixed dummy hash uses the current parameters.
- Command: `python -m pytest core/tests/test_account_api.py core/tests/integration/test_accounts.py -k nfr_sec_06 -m "integration or not integration"`
  with `TEST_POSTGRES_URL` set
- Exit code: 0 (`test_nfr_sec_06_password_stored_as_salted_adaptive_hash`,
  `test_nfr_sec_06_hash_is_salted_argon2id`, `test_nfr_sec_06_dummy_hash_costs_as_much_as_a_real_one`)
- Verdict: PASS

### 5.2 `POST /api/v1/accounts`

- Claim: registration creates a passenger, and the response validates against `Account` with no password or
  hash. An email that differs only in case gets `409 EMAIL_ALREADY_REGISTERED`. An 11-character password, an
  invalid email or a `role` field gets `400 VALIDATION_ERROR` and creates no account. Of two concurrent
  registrations, one succeeds and one gets `409`. With the database down the answer is
  `503 DEPENDENCY_UNAVAILABLE`.
- Command: `python -m pytest core/tests/test_account_api.py core/tests/integration/test_accounts.py -k fr_acc_01 -m "integration or not integration"`
- Exit code: 0 (18 passed: `test_fr_acc_01_passenger_registers`, `test_fr_acc_01_duplicate_email_any_case_conflict`,
  `test_fr_acc_01_invalid_input_or_role_field_rejected`, `test_fr_acc_01_concurrent_registrations_one_account`,
  `test_fr_acc_01_database_down_dependency_unavailable`, `test_fr_acc_01_invalid_input_rejected_before_database`)
- Command: the two concurrency tests 10 times in a row against a fresh PostgreSQL
- Exit code: 0 (0 failing runs out of 10)
- Verdict: PASS

### 5.3 `POST /api/v1/sessions`

- Claim: valid credentials, with the email in any letter case, return `Bearer` and `expires_in` 1800. The token's
  claims validate against `access-token-v1.schema.json` and the token verifies with the public key. A wrong
  password and an unknown email get the same `401 INVALID_CREDENTIALS` and message, and an unknown email still
  costs one argon2id check. With the database down the answer is `503` and no token.
- Command: `python -m pytest core/tests/test_account_api.py core/tests/integration/test_accounts.py -k fr_acc_02 -m "integration or not integration"`
- Exit code: 0 (5 passed: `test_fr_acc_02_valid_credentials_issue_token`,
  `test_fr_acc_02_wrong_password_and_unknown_email_same_invalid_credentials`,
  `test_fr_acc_02_database_down_dependency_unavailable`, `test_fr_acc_02_unknown_email_still_runs_one_password_check`,
  `test_fr_acc_02_login_issues_token_with_injected_clock`)
- Verdict: PASS

### 5.4 `GET` and `PATCH /api/v1/accounts/me`

- Claim: an account reads itself and changes its display name, other accounts are unchanged, and responses
  validate against `Account`. An empty body or `email`, `role` or `password` gets `400` and leaves the row
  unchanged. A missing or malformed token gets `401` before the database is touched. A deleted account's
  unexpired token gets `401`.
- Command: `python -m pytest core/tests/test_account_api.py core/tests/integration/test_accounts.py -k fr_acc_03 -m "integration or not integration"`
- Exit code: 0 (15 passed: `test_fr_acc_03_read_own_account`,
  `test_fr_acc_03_change_display_name_other_accounts_unchanged`, `test_fr_acc_03_empty_or_immutable_fields_rejected`,
  `test_fr_acc_03_no_token_unauthenticated`, `test_fr_acc_03_deleted_account_token_unauthenticated`)
- Verdict: PASS

### 5.5 `DELETE /api/v1/accounts/me`

- Claim: deletion anonymises the row, keeps the id, sets `deleted_at` from the injected clock and appends exactly
  one `core.account.deleted`, whose envelope validates against `core.account.deleted-v1.schema.json`. Former
  credentials get `401` and the email can be registered again. A repeated or concurrent deletion gets `204` with
  one event. If the outbox write fails, the answer is `503` and both the anonymisation and the event are rolled
  back. Staff get `403`. A request without a token gets `401` and changes nothing.
- Command: `python -m pytest core/tests/test_account_api.py core/tests/integration/test_accounts.py -k fr_acc_05 -m "integration or not integration"`
- Exit code: 0 (10 passed: `test_fr_acc_05_passenger_deletes_account_one_event`,
  `test_fr_acc_05_deleted_account_cannot_log_in_email_reusable`, `test_fr_acc_05_repeated_deletion_no_second_event`,
  `test_fr_acc_05_concurrent_deletions_one_event`, `test_fr_acc_05_outbox_failure_rolls_back_deletion`,
  `test_fr_acc_05_staff_cannot_delete_forbidden`, `test_fr_acc_05_no_token_unauthenticated` and two service tests)
- Verdict: PASS

### 5.6 Nothing secret in the logs

- Claim: log lines captured over a registration, a failed login, a successful login and a profile read contain
  none of the passwords, the stored hash, the token or the email. The flow does write log lines ("Account
  registered", "Login failed"), so the check is not run on an empty log.
- Command: `python -m pytest core/tests/integration/test_accounts.py -k no_password_hash_or_token_in_logs -m integration`
- Exit code: 0 (1 passed)
- Verdict: PASS

### 6.1 First staff account command

- Claim: `python -m core.accounts.bootstrap_staff` creates a staff account that can log in and gets role
  `staff`. A rerun changes nothing. It refuses a passenger's email without changes. It fails, naming the
  variable, when `STAFF_BOOTSTRAP_EMAIL`, `STAFF_BOOTSTRAP_PASSWORD` or `CORE_DATABASE_URL` is missing. Its
  output never contains the password. The placeholders are in `.env.example` and README explains how to run it.
- Command: `python -m pytest core/tests/integration/test_bootstrap_staff.py tests/test_deployment_config.py -m "integration or not integration"`
- Exit code: 0 (10 passed: `test_fr_acc_04_bootstrap_creates_staff_that_can_log_in`,
  `test_fr_acc_04_bootstrap_rerun_changes_nothing`, `test_fr_acc_04_bootstrap_refuses_passenger_email`,
  `test_fr_acc_04_bootstrap_missing_variable_fails` and the deployment configuration tests)
- Command: `env -u STAFF_BOOTSTRAP_EMAIL python -m core.accounts.bootstrap_staff`
- Exit code: 2 (`required environment variable STAFF_BOOTSTRAP_EMAIL is missing`), as expected
- Verdict: PASS

### 7.1 Deploy job generates a throwaway key pair

Re-implemented on 2026-12-07: the first version mapped the keys from secrets of a GitHub environment
`development` (see "Drift found in the planning artifacts").

- Claim: the deploy job has no `environment` and no `secrets.JWT` reference. Its step "Generate a throwaway
  access-token key pair" runs before the deployment and exports `JWT_PRIVATE_KEY` and `JWT_PUBLIC_KEY` through
  `$GITHUB_ENV`. Run as written, the step's script prints no key material and exports a private key that core's
  loader accepts and the matching public key. No tracked or untracked, non-ignored file contains a PEM private
  key, and `.env.example` keeps placeholders. README "Signing keys per environment (ADR-008)" says where each
  environment gets its keys and how production rotates.
- Command: `python -m pytest tests/test_deployment_config.py -v`
- Exit code: 0 (5 passed: `test_nfr_sec_02_deploy_job_generates_a_throwaway_key_pair`,
  `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, `test_nfr_sec_02_no_key_material_committed`
  and the two existing tests)
- Verdict: PASS

### 7.2 Smoke step after the health probes

- Claim: the deploy job's smoke step registers a passenger with a random email, logs in, reads
  `GET /api/v1/accounts/me` and fails the job on any non-2xx answer.
- Command (local rehearsal, 2026-12-07): the key step's `run` script extracted from the workflow with
  `GITHUB_ENV` pointing at a scratch file, its two values exported in the shell, then
  `docker compose --env-file .env.example up --build -d --wait`, then the smoke step's `run` script extracted
  from the workflow
- Exit code: 0, 0, 0 ("Generated an RSA 2048 key pair for this run."; all services healthy; "Registration
  succeeded.", "Login succeeded.", "Account smoke check passed.")
- Verdict: DEFERRED
- Rationale: the task is verified by the pull request's CI run (`gh run view <id> --log`), which needs a pushed
  branch. No GitHub setup is needed any more.
- Follow-up: after the push, check the CI run's log and record the run id here. Task 7.2 stays unchecked
  until then. Done on 2026-12-07, see "Changes after the PR #83 review".

### 7.3 Missing secret fails the deployment

- Claim: with `JWT_PRIVATE_KEY` empty, core exits with an error naming `JWT_PRIVATE_KEY` and `up` fails. The
  same happens with the `.env.example` placeholder. The logs contain no key material and not the placeholder
  value.
- Command: `JWT_PRIVATE_KEY= JWT_PUBLIC_KEY= docker compose --env-file .env.example up core -d --wait`, then
  `docker compose logs core`; repeated with the placeholder from `.env.example`
- Exit code: 1 (`container metroisjustabus-core-1 exited (1)`; log: `ConfigurationError: Required environment
  variable JWT_PRIVATE_KEY is missing`); 1 (log: `JWT_PRIVATE_KEY is not a valid unencrypted PEM private key`);
  `grep -c BEGIN` and `grep -c replace-with-rs256` on the logs both returned 0
- Verdict: PASS

### 8.1 Lint, tests and validation

Rerun on 2026-12-07 after the PR #83 review changes (4.3, 6.2, 7.1 masking), on the branch head `5e298ef`
plus those changes. The 2026-12-06 numbers (224 passed, 89 deselected; 89 passed) predated the merge of
#80, #77 and #76 and are replaced.

- Command: `make test`
- Exit code: 0 (258 passed, 96 deselected)
- Command: `make test-integration`
- Exit code: 0 (96 passed)
- Command: `openspec validate --all --strict`
- Exit code: 0 (6 passed)
- Command: `openspec validate add-accounts-and-authentication --strict`
- Exit code: 0
- Command: `make lint`
- Exit code: 2. Ruff passed (`All checks passed!`), then `npm: not found`: this machine has Node but no npm.
- Substitute command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
  and `docker compose --env-file .env.example build web`, whose Dockerfile runs `npm ci && npm run build`
- Exit code: 0, 0
- Verdict: PASS. This change does not touch `web/`, and CI's frontend job runs the npm half of `make lint` on the
  pull request.

### 8.2 This review

- Claim: every task and every requirement in scope has a claim with a verdict, and each DEFERRED claim has a
  follow-up.
- Verdict: PASS. Rechecked on 2026-12-07 after the PR #83 review changes: 4.3, 6.2, 7.1, 7.2 and 8.1 have fresh
  evidence (see "Changes after the PR #83 review"), and the remaining DEFERRED claims point to issue #92, the
  ticketing and notification features, issue #74 and FEAT-CORE-07.

## Requirements

| Requirement | Evidence | Verdict |
|---|---|---|
| FR-ACC-01 (Must) | 5.2 | PASS |
| FR-ACC-02 (Must) | 4.1, 5.3 | PASS |
| FR-ACC-03 (Must) | 1.1, 5.4 | PASS |
| FR-ACC-04 (Must) | 4.2 (test-only route, TD-008), 6.1 | PASS |
| FR-ACC-05 (Could) | 2.2, 5.5 | PASS |
| NFR-SEC-01 (Must) | 3.2, 4.1, 4.2, 5.4, 5.5 in core | PASS for core; other backends DEFERRED (see below) |
| NFR-SEC-02 (Must) | 1.2, 3.2, 6.2, 7.1, 7.3; CI runs 47858615268 and 47914375126 | PASS |
| NFR-SEC-06 (Must) | 5.1, 5.6, 5.2 (no hash in responses), 5.5 (anonymisation) | PASS |
| NFR-SEC-08 | 5.2 validation; login rate limiting missing | DEFERRED in part (issue #92) |
| NFR-REL-02 | 5.5 (event written in the deletion's transaction; rollback on failure) | PASS |

## Deferred claims expected by the design

- **Login rate limiting (NFR-SEC-08).** Login has no rate limit or lockout. argon2id makes each guess expensive
  (TD-001), but repeated guessing is not slowed down further. Follow-up: issue #92 (rate limiting on
  `POST /api/v1/sessions`), opened on 2026-12-07 at the human's request.
- **Token checks in ticketing and notification (NFR-SEC-01).** `platform_common.auth` is ready for them
  (`load_public_key`, `TokenVerifier`, `install_auth`, `require_auth`), but they have no protected endpoints
  yet. Follow-up: their feature changes adopt the module with `JWT_PUBLIC_KEY`.
- **Tokens of deleted accounts outside core.** Core rejects them on `/accounts/me`, but ticketing and
  notification will accept them until they expire (at most 30 minutes, ADR-005). Follow-up: issue #74.
- **Publishing `core.account.deleted`.** The event is written to the outbox, but nothing publishes it yet.
  Follow-up: the outbox relay of FEAT-CORE-07.

## Changes beyond the task list

Each follows from the specified behaviour. All are listed here so the reviewer can check them.

- `core/outbox.py`: `append` wraps `data` in `Jsonb`, because psycopg 3 cannot adapt a dict and the first real
  outbox write (deletion) failed without it. It also turns database errors into `DependencyUnavailable`, so a
  failed outbox write answers `503` as the spec requires (5.5).
- `platform_common.events.event_envelope`: optional `occurred_at`, so the event carries the deletion instant from
  the injected clock (TD-006). Existing callers are unchanged.
- `platform_common.runtime.utc_instant`: the `...Z` formatting moved out of `core/trips/service.py` so accounts
  reuse it (DRY). Trips behave the same; their tests pass.
- `Makefile` `compose-up`/`compose-down` and the README now use `.env` (written by `make dev-keys`) instead of
  `.env.example`, because core now refuses the placeholder key by design (TD-009, spec "Placeholder signing
  key"). CI keeps `--env-file .env.example` and overrides the keys with the pair it generates (TD-010).
- The deploy job gets a "Show service logs on failure" step, so a missing or invalid key shows core's error, which names
  `JWT_PRIVATE_KEY`, in the job output (spec "Signing key missing or invalid").
- Core logs "Account registered", "Login succeeded", "Login failed" and "Account deletion requested" with the
  account id only, which gives the 5.6 log test real lines to check.

## Recheck after #78 merged into the branch

On 2026-12-06 `main` (`fb319dc`, with #78 "deploy main to production vm with rollback" and #82) was
fast-forwarded into the branch, with this change's uncommitted work reapplied without conflicts.

- Claim: lint, unit and integration tests and strict validation still pass on the merged tree.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`;
  `make test`; `make test-integration`; `openspec validate --all --strict`
- Exit code: 0; 0 (224 passed); 0 (89 passed); 0 (4 passed)
- Verdict: PASS

- Claim: the merged compose file (image tags per commit, `restart: unless-stopped`, database and broker
  passwords from the env file) starts the whole stack with a fresh key pair passed as shell variables, as the CI
  deploy job does, and the smoke check of the job passes.
- Command: `JWT_PRIVATE_KEY=… JWT_PUBLIC_KEY=… docker compose --env-file .env.example up --build -d --wait`,
  then the register, login and `GET /api/v1/accounts/me` calls of the "Smoke-check" step
- Exit code: 0 (all eight services healthy, three backends `ready`); 0
- Verdict: PASS

- Claim (7.3 again): with `restart: unless-stopped`, core with an empty or placeholder key keeps restarting
  instead of exiting once, `up --wait` still fails, the log names `JWT_PRIVATE_KEY` and holds no key material
  and not the placeholder. In production, the `deploy-production` probes of ADR-006 then fail and the job rolls
  back.
- Command: `JWT_PRIVATE_KEY= JWT_PUBLIC_KEY= docker compose --env-file .env.example up core -d --wait --wait-timeout 60`,
  `docker compose ps -a core`, `docker compose logs core`; repeated with the placeholder
- Exit code: 1 (`container metroisjustabus-core-1 is unhealthy`, state `restarting`, log `Required environment
  variable JWT_PRIVATE_KEY is missing`); 1 (log `JWT_PRIVATE_KEY is not a valid unencrypted PEM private key`);
  `grep -c BEGIN` and `grep -c replace-with-rs256` on the logs returned 0
- Verdict: PASS

- Finding: a local `.env` written by `make dev-keys` before #78 lacks `CORE_DB_PASSWORD`,
  `TICKETING_DB_PASSWORD`, `NOTIFICATION_DB_PASSWORD` and `RABBITMQ_PASSWORD`, so `docker compose --env-file .env`
  stops with the name of the missing variable. The README now says to copy new `.env.example` lines into `.env`.
  `infra/dev_keys.py` deliberately does not add them: on the VM it would fill production with development
  passwords. The README's "Running migrations" commands now use `.env` too, because core refuses the
  placeholder key of `.env.example`.

## Recheck after #80, #77 and #76 merged into the branch

On 2026-12-07 `main` (`fd5bf4b`: #80 in-app notifications and ADR-007, #77 web account screens, #76 ticketing
schema and contracts) was fast-forwarded into the branch, with this change's uncommitted work reapplied
without conflicts.

- Claim: lint, unit and integration tests and strict validation pass on the merged tree, and archive would no
  longer refuse the accounts delta.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`;
  `make test`; `make test-integration`; `openspec validate --all --strict`;
  `openspec validate add-accounts-and-authentication --strict`
- Exit code: 0; 0 (254 passed); 0 (94 passed); 0 (6 passed, no "Archive would refuse" notice); 0
- Verdict: PASS

- Claim: the web client of #77 (`web/src/api/coreAccounts.ts`) works against this change's core through the
  web proxy: registration and login answer well within its 1 s mutation timeout although they hash with
  argon2id, `GET /me` returns exactly the five `Account` fields it reads, and `PATCH`, `DELETE` and the
  `401` error shape match what it handles.
- Command: stack up with a fresh key pair, then five register and login calls, `GET`, `PATCH` and `DELETE`
  `/api/v1/accounts/me` and an unauthenticated `GET /me`, all through `http://localhost:8080/api/core`
- Exit code: 0 (`201` in 0.07 to 0.10 s, `200` in 0.06 to 0.09 s; fields `account_id`, `created_at`,
  `display_name`, `email`, `role`; `200`; `204`; `401` `AUTHENTICATION_REQUIRED` with `correlation_id`)
- Verdict: PASS. The 1 s timeout leaves little margin on a slower production VM; measure there after the first
  deploy (NFR-PRF-05).

## Drift found in the planning artifacts

Each item was found during implementation and fixed in the planning artifacts on 2026-12-06, after the human
agreed:

- TD-010 named "task 6.1" for creating the `development` environment; it was task 1.3. Fixed, and later made
  moot by the switch below.
- TD-010, the Goals, TD-007, the Migration Plan, the proposal and task 1.2 assumed that production would get a
  GitHub `production` environment. They now say that production keeps its secrets in the VM's git-ignored `.env`
  (ADR-006, #78), as revised ADR-008 records. Fixed.
- The secrets ADR was numbered 007, but #78 merged ADR-006 (production deployment) and #80 was renumbered and
  merged with its in-app notifications ADR as ADR-007. The secrets ADR is now `docs/adr/008-deployment-secrets.md`, builds on
  ADR-006, and every reference (README, CI workflow, `infra/dev_keys.py`, deployment test, design, proposal,
  tasks) says ADR-008. Fixed on 2026-12-06 at the human's request.
- The proposal and design cited the token ADR as ADR-004. It is ADR-005 (`docs/adr/005-token-signing.md`), and
  ADR-004 is database migrations. Fixed.
- On 2026-12-07 the human decided that the CI development deployment, which is thrown away at the end of every
  run, generates its key pair in the job instead of reading secrets of a GitHub environment `development`. No
  repository admin step is needed, fork pull requests deploy too, and production's path (the VM's `.env`) was
  never tested by the GitHub secrets anyway. Revised: the spec delta's requirement sentence and its two
  scenarios ("Signing keys generated for each deployment", "Signing key missing or invalid"), TD-010, the risks
  and the Migration Plan in design.md, the proposal, task 1.2's wording and task 7.1, and ADR-008. Task 1.3
  (create the GitHub environment) was removed. Task 7.1 was re-implemented and re-verified (see 7.1).
- On 2026-12-07 `main` gained #77 (web account screens), whose archived change created the main spec
  `openspec/specs/accounts/spec.md` with the web's requirements, including one named "Account deletion". This
  change's delta added a core requirement with the same name, which archive would refuse ("ADDED failed for
  header ... already exists"). The core requirement is renamed "Own account deletion", so both stay: the web
  one describes the screen, this one what core does. The main spec's Purpose still mentions only the web
  application; it can be widened when this change is archived.

## Changes after the PR #83 review

On 2026-12-07 the reviews on PR #83 (the AI review, the repository owner and notification's owner) asked for:
the staff bootstrap to refuse the `.env.example` placeholder password, `accounts` listed as a modified
capability without a delta `## Purpose`, a canonical `sub` check taken over from PR #81, the TD-007 command with
`-e`, `cryptography` in the proposal's dependencies, and fresh 7.2 and 8.1 evidence. The human agreed to the
planning revisions (proposal, spec delta, design TD-003 and TD-007, tasks 4.3, 6.2 and reopened 8.1 and 8.2)
before the code changed. `openspec validate add-accounts-and-authentication --strict` passed after the revision.

### 4.3 Canonical `sub`

- Claim: a correctly signed token whose `sub` is a UUID in upper case, without hyphens, in braces or as
  `urn:uuid:` gets `401 AUTHENTICATION_REQUIRED` before the handler runs; all earlier token tests still pass.
- Command: `python -m pytest tests/test_auth.py -k non_canonical` before the change, then `python -m pytest tests/test_auth.py`
- Exit code: 1 (4 failed, the test written first); 0 (34 passed, including the four
  `test_nfr_sec_01_non_canonical_subject_rejected` cases)
- Verdict: PASS

### 6.2 Placeholder staff password refused

- Claim: the bootstrap command exits 2 with an error naming `STAFF_BOOTSTRAP_PASSWORD` and without its value, and
  creates no account, when the password starts with `replace-with-`, including the value in `.env.example`.
- Command: `python -m pytest core/tests/integration/test_bootstrap_staff.py tests/test_deployment_config.py -m "integration or not integration"`
  (PostgreSQL 17 in a throwaway container), first with only the test, then with the change
- Exit code: 1 (2 failed, 6 passed); 0 (13 passed, including both
  `test_fr_acc_04_bootstrap_placeholder_password_fails` cases)
- Command: the reviewer's reproduction, `python -m core.accounts.bootstrap_staff` with the `.env.example` values
  `staff@example.org` and `replace-with-staff-password`
- Exit code: 2 (`STAFF_BOOTSTRAP_PASSWORD is still the .env.example placeholder`), before any database connection
- Verdict: PASS

### 7.2 Smoke step in the pull request's CI run

- Claim: the deploy job of the PR's CI run registered a passenger, logged in and read `GET /api/v1/accounts/me`.
- Command: `gh run view 47858615268` (CI/CD Pipeline on `5e298ef`), then
  `gh api repos/{owner}/{repo}/actions/jobs/146767888871/logs` for "Container Build & Development Deployment"
- Exit code: 0 (all jobs `success`, production deploy `skipped` on a pull request); the log shows
  "Generated an RSA 2048 key pair for this run.", "Registration succeeded.", "Login succeeded." and
  "Account smoke check passed."
- Verdict: PASS

### Finding: the CI log prints the throwaway private key (7.1 reopened)

- Claim checked: 7.1 says the key step exports the pair "without printing them".
- Command: `grep -n "BEGIN PRIVATE KEY"` on the same job log
- Result: 10 hits. GitHub prints every later step's `env:` block, and values written to `$GITHUB_ENV` are not
  masked, so the full PEM appears in 9 step headers. `docker compose --env-file .env.example config` prints it
  once more in the resolved configuration. `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`
  only checks the step's own `run` script, so it passed.
- Verdict: FAIL for 7.1's "without printing" claim. Impact: the key signed tokens only for that run's stack,
  which is torn down at the end of the job; production (`deploy-production`) does not route keys through
  `$GITHUB_ENV` and does not run `compose config`. Still against NFR-SEC-02 and the rule that logs hold no
  secrets, and every public run of the repository shows it.

- Fix (7.1, agreed with the human on 2026-12-07): the key step registers every line of the private key with
  `::add-mask::` before writing it to `$GITHUB_ENV`. A mask applies to all later output of the job, so it also
  covers the step `env:` headers and `compose config`. The human chose this fix alone; `compose config --quiet`
  and a test asserting the masks were left out as less important.
  `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it` runs the step outside GitHub, where the
  `::add-mask::` commands reach stdout; it now ignores those lines, which GitHub consumes and never shows.
- Command: `python -m pytest tests/test_deployment_config.py`; `python -m ruff check shared core tests`
- Exit code: 0 (5 passed); 0
- Verdict: DEFERRED. Reason: masking happens only on GitHub's runner. Follow-up: after the push,
  `grep -c "BEGIN PRIVATE KEY"` on the new run's deploy job log must return 0 (or only masked `***` lines);
  then tick 7.1.
- Command (after the push): `gh api repos/{owner}/{repo}/actions/jobs/146961589979/logs`, the "Container Build &
  Development Deployment" job of CI run 47914375126 on `446b671`; `grep -c "BEGIN PRIVATE KEY"` and a search for
  base64 key lines
- Exit code: run `success` (all jobs; production deploy `skipped` on a pull request). `BEGIN PRIVATE KEY`: 0
  hits. Every `JWT_PRIVATE_KEY` in step `env:` headers and in `compose config` shows `***`. The 11 remaining
  base64 key lines all start `MIIBIjAN`, the public key, which is not secret and is not masked. The smoke step
  printed "Registration succeeded.", "Login succeeded." and "Account smoke check passed." again.
- Verdict: PASS. 7.1 ticked.

### ADR-005 marked Accepted

- Decision (human, 2026-12-07): ADR-005 (RS256 key pair) goes from Proposed to Accepted in this pull request,
  which implements it. Notification's owner agreed on PR #83 to keep core's token check; if another owner
  objects in the review, the status changes again before merge. Answers notification's owner's question on
  PR #83. Proposal "Impact > Documents" updated to match.
