# Design

## Context

See proposal.md for motivation and specs/ for the required behaviour.

- The `accounts` table exists since `003_accounts.sql`: role check, unique `lower(email)`, and checks that active
  rows have credentials and deleted rows are anonymised (archived TD-010). `core_app` has read and write access
  through the default privileges in `002_application_privileges.sql`. No migration is needed.
- `contracts/openapi/core-v1.yaml` already specifies the five account and session operations, their schemas and
  error codes. ADR-005 and `contracts/tokens/access-token-v1.schema.json` fix the token: RS256, claims `sub`,
  `role`, `iss`, `aud`, `iat`, `exp`, 30-minute lifetime, private key in core only, public key by configuration.
- Core follows handler -> service -> repository per module (`core/trips/` is the existing example). Errors use
  `platform_common.runtime.error_response`; `DependencyUnavailable` maps to `503`.
- `Outbox.append` writes an event on the caller's connection, so it joins the caller's transaction. Nothing
  publishes from the outbox yet; the relay arrives with FEAT-CORE-07.
- The CI deploy job runs `docker compose --env-file .env.example`, where the JWT keys are placeholders. Core runs
  `python -m core.app`, which builds the app at import time.
- Issue #73 (in-app notifications only) means accounts gain no contact data. Issue #74 (other backends rejecting
  tokens of deleted accounts) is decided separately.

## Goals / Non-Goals

**Goals:**

- One token check, written once, that ticketing and notification can adopt without changes.
- Every auth failure answered before business logic runs, with codes clients can branch on.
- Deletion that is atomic with its event and safe to retry.
- Key configuration through the same environment variables in development CI and production.

**Non-Goals:**

- Ticketing and notification adopting the token check (their features), and their reaction to
  `core.account.deleted` (#73, #74).
- Rate limiting, lockout, refresh tokens, password change or reset, staff management endpoints.
- Publishing events from the outbox (FEAT-CORE-07).

## Decisions

### TD-001: argon2id for password hashes

Serves: NFR-SEC-06.

Passwords are hashed with argon2id through `argon2-cffi`, with the library's default parameters (RFC 9106
low-memory profile: time cost 3, 64 MiB, parallelism 4). The encoded hash carries its own salt and parameters,
so parameters can be raised later without a migration.

- Rejected: bcrypt. It only uses the first 72 bytes of a password, and the contract accepts up to 200
  characters, so long passwords would be cut without the passenger knowing.
- Rejected: PBKDF2. Not memory-hard, so far cheaper to attack with GPUs.
- Rejected: scrypt. Acceptable, but argon2id is the first recommendation of the OWASP password storage guidance
  and has the simpler Python API.

### TD-002: PyJWT for signing and verifying

Serves: NFR-SEC-01, FR-ACC-02.

Core signs and every backend verifies with `PyJWT[crypto]`. Verification pins `algorithms=["RS256"]` and
requires `sub`, `role`, `iss`, `aud`, `iat` and `exp`, which closes the `none` and HS256-with-public-key attacks
by construction. Leeway is 0: all components read UTC from synchronised hosts.

- Rejected: authlib. Covers OAuth flows we do not have; larger dependency for the same result.
- Rejected: python-jose. Rarely maintained.

### TD-003: One shared token check in `platform_common.auth`

Serves: NFR-SEC-01, FR-ACC-04, invariant 2.

`shared/platform_common/auth.py` provides:

- a verifier built from a public key and an injectable clock, returning the account id and role or raising an
  authentication error. It also requires `sub` in the exact form of `common-v1.schema.json#/$defs/uuid`
  (lower case, hyphenated), because `uuid.UUID()` alone also accepts upper case, no hyphens, braces and
  `urn:uuid:`;
- a Flask decorator `require_auth(role=None)` that reads `Authorization: Bearer`, verifies, checks the role,
  stores the account id and role on `g`, and otherwise answers `401 AUTHENTICATION_REQUIRED` or
  `403 FORBIDDEN` with `error_response` before the handler runs.

Each component builds its verifier at startup from its own configuration: ticketing and notification from
`JWT_PUBLIC_KEY`, core from the public half of its private key (TD-009). No component calls another to check a
token, so token checks keep working while core is down (NFR-AVL-02).

- Rejected: a copy per component. Three copies of security code drift apart (DRY).
- Rejected: an authentication gateway in front of the backends. A new component and path, needing an ADR, for
  what a library does.
- Rejected: the `require_role` module of PR #81 (notification). Core issues the tokens, so core owns the check,
  and this module checks the key at startup. Its canonical `sub` check was taken over (above). Agreed with
  notification's owner on PR #83; #81 adopts this module after #83 merges.
- Because ticketing and notification will run this code, their owners approve this module in the pull request.

### TD-004: Login failures look the same

Serves: FR-ACC-02, NFR-SEC-08.

An unknown email and a wrong password both answer `401 INVALID_CREDENTIALS` with one message. For an unknown
email, the service still verifies the password against a fixed dummy argon2id hash, so the response time does not
reveal whether the email is registered. Deleted accounts have no email, so they fall into the unknown-email path.
Emails are compared with `lower(email)`, matching the unique index.

- Rejected: separate `ACCOUNT_NOT_FOUND` and `WRONG_PASSWORD` codes. They let anyone test which emails have
  accounts. Registration's `409 EMAIL_ALREADY_REGISTERED` still reveals this, which the contract accepted so that
  passengers get a useful message.

### TD-005: One code for every token failure

Serves: NFR-SEC-01, FR-ACC-04.

Missing, malformed, wrongly signed, wrongly addressed and expired tokens all answer `401
AUTHENTICATION_REQUIRED`; a valid token with the wrong role answers `403 FORBIDDEN`. On core's own
`/accounts/me` endpoints, a token whose account has been deleted answers `401 AUTHENTICATION_REQUIRED`, because
the handler reads the row anyway.

- Rejected: a separate `TOKEN_EXPIRED` code. Web logs in again in every 401 case, so the code would add no branch.
- Not chosen here: an `ACCOUNT_DELETED` code. Issue #74 proposes it together with the cross-service behaviour;
  adding it later is additive.

### TD-006: Deletion is one conditional update plus the event

Serves: FR-ACC-05, NFR-SEC-06, NFR-REL-02, invariants 3, 5 and 6.

In one transaction: `UPDATE accounts SET email = NULL, password_hash = NULL, display_name = NULL, deleted_at =
<now> WHERE id = <sub> AND role = 'passenger' AND deleted_at IS NULL RETURNING id`. If a row is returned, append
`core.account.deleted` (`event_id` random UUID, `event_version` 1, `occurred_at` = the deletion instant,
`producer` `core`, the request's correlation ID, `data.account_id`) on the same connection, then commit. The
handler answers `204`.

- No row returned and the account is already deleted: answer `204` with no event. DELETE is idempotent, so a
  client that timed out can retry safely.
- No row returned and the account is staff: answer `403 FORBIDDEN`. The first staff account is created by
  TD-007, and deleting the only one would lock everyone out of staff functions.
- Concurrent deletions: the row lock taken by the first `UPDATE` makes the second wait and then match no row,
  so only one event is written.
- A failure anywhere rolls back both the anonymisation and the event; the handler answers `503`.
- The time comes from an injected clock, so tests need no real clock.
- Rejected: deleting the row. Other components keep the account id in their history (archived TD-010).
- Rejected: a separate publish after commit. A crash between commit and publish would lose the event.

### TD-007: First staff account from a command

Serves: FR-ACC-04, NFR-SEC-02.

`python -m core.accounts.bootstrap_staff` reads `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD` from the
environment, never from arguments (arguments show up in process lists and shell history). It connects as the
application user and:

- creates a staff account when the email is free;
- does nothing and exits 0 when a staff account with that email exists;
- exits non-zero without changing anything when the email belongs to a passenger. It never promotes an account;
- exits 2 without changing anything when the password starts with `replace-with-`, the prefix of every
  `.env.example` placeholder, so a `.env` copied from the example cannot create a staff account whose password is
  in git. TD-009 rejects the placeholder signing key for the same reason.

It is run once per environment:
`docker compose run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD core python -m core.accounts.bootstrap_staff`
locally (core's `environment:` in `docker-compose.yml` does not pass these variables, so `-e` is needed), and once
on the production VM with the bootstrap variables set in its `.env` (README).

- Rejected: a migration. It would put the password in git (archived TD-010).
- Rejected: a staff registration endpoint guarded by a shared secret. More attack surface for a one-off action.

### TD-008: FR-ACC-04 is proven on a test-only route

Serves: FR-ACC-04, NFR-TST-07.

Core has no staff endpoint yet. The acceptance and failure tests for the staff role mount a route protected by
`require_auth(role="staff")` in the test app only. FEAT-CORE-03's admin endpoints get their own acceptance tests
with the same decorator.

- Rejected: a placeholder staff endpoint. It would be dead code in the contract.

### TD-009: Signing key checked at startup, two formats accepted

Serves: NFR-SEC-02, NFR-CI-09.

`create_app` loads `JWT_PRIVATE_KEY` with `cryptography`, requires an RSA key of at least 2048 bits and derives
the public key from it. A missing, unparseable or non-RSA key raises `ConfigurationError` naming the variable and
never its value, so the container exits and the deploy check fails fast. The loader accepts both a real
multi-line PEM (what `openssl` writes) and the one-line `\n`-escaped form that `make dev-keys` writes, by
turning literal `\n` into newlines when the value has no real newline.

Tests generate a key pair per test session and set it before importing `core.app`.

- Rejected: loading the key on the first login. A broken key would only show up when someone tries to log in.
- Rejected: a separate `JWT_PUBLIC_KEY` for core. The public key is derivable from the private one; a second
  variable could disagree with it.

### TD-010: CI generates a throwaway key pair per run; production keeps its keys in the VM's `.env`

Serves: NFR-SEC-02, NFR-DEP-02, NFR-DEP-05, NFR-CI-05.

The development deployment is thrown away at the end of every run, so its key pair can be too. The deploy job's
first step generates a fresh RSA 2048 pair with `openssl` and exports it as `JWT_PRIVATE_KEY` and
`JWT_PUBLIC_KEY` through `$GITHUB_ENV`, with a random heredoc delimiter, without printing it. Docker compose gives
shell variables priority over `--env-file` values, so the placeholders in `.env.example` are overridden without
a second file. The key exists only on the runner for the length of the job. After the health probes, a smoke step registers a passenger with a random email, logs in and calls
`GET /api/v1/accounts/me`; any failure fails the deployment. The environment is torn down at the end, so the
smoke account does not persist.

Production does not generate keys. The `deploy-production` job (ADR-006, #78) deploys the persistent stack on
the university VM with `docker compose --env-file .env`, and production's secrets live only in the git-ignored
`/opt/metroisjustabus/.env` there, with its own key pair (separate credentials, NFR-DEP-02). A VM administrator
writes them before this change reaches `main` (`python infra/dev_keys.py /opt/metroisjustabus/.env`), because
that merge deploys immediately.

- Nobody sets anything up in GitHub, and pull requests from forks deploy the same way, because no GitHub secret
  is involved.
- Rotation: development rotates on every run. Production: generate a new pair into the VM's `.env` and redeploy
  all backends. Tokens signed with the old key stop verifying and passengers log in again, at most 30 minutes
  earlier than they would have.
- Where each environment keeps its secrets is a project-wide decision (NFR-SEC-02), recorded as ADR-008 (task 1.2).
- Rejected: secrets of a GitHub environment `development` (the first version of this decision). A repository
  admin would have to create and rotate them, fork pull requests would get no secrets, and the job would still
  not test production's path, which reads the VM's `.env` and no GitHub secret.
- Rejected for now: a GitHub `production` environment that writes the VM's `.env`. One mechanism and required
  reviewers as a gate, but the team chose the VM-local `.env` of ADR-006, which keeps production credentials off
  GitHub.
- Rejected: a development key pair committed to the repository. Violates NFR-SEC-02.

### Interactions across components

| Interaction | Mode and why | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| web -> core: register, login, profile, delete | Synchronous REST: the passenger waits for the answer (NFR-COM-01) | `contracts/openapi/core-v1.yaml` | Set by web (FEAT-WEB-02). Web may retry the idempotent calls (GET, PATCH, DELETE, login); registration is not retried automatically, and a retry after a lost answer gets `409` | Core down: web shows the error and stays usable for cached public data; core's database down: `503 DEPENDENCY_UNAVAILABLE` | Registration: unique index gives `409`; deletion: conditional update gives one event (TD-006) | Single database, one transaction |
| core -> notification: `core.account.deleted` | Asynchronous event through the outbox: the deletion must not wait for notification (NFR-COM-02, NFR-AVL-01) | `contracts/events/core.account.deleted-v1.schema.json` | Relay and broker retries arrive with FEAT-CORE-07 | Broker or notification down: the event waits in the outbox | Consumers deduplicate on `event_id` | Outbox written in the deletion's transaction (invariant 6) |
| ticketing, notification <- core's key | No runtime call: the public key comes from configuration (ADR-005) | `contracts/tokens/access-token-v1.schema.json` | None needed | Core down does not affect token checks elsewhere | Not applicable | Key pair rotated together (TD-010) |

### Data

Owner: core. No new table or column, so no migration and nothing to keep compatible with the previous release.
Lifecycle and retention follow archived TD-016: an account stays active until deleted, then the anonymised row
(id, role, creation and deletion instants) is kept indefinitely because other components' history refers to it.
Outbox rows of `core.account.deleted` hold only the account id.

## Risks / Trade-offs

- [No rate limiting on login] → argon2id makes each guess expensive; the risk is recorded as a deferred claim in
  review.md against NFR-SEC-08 with a follow-up issue.
- [argon2id uses 64 MiB per hash, so many parallel logins raise core's memory use] → acceptable at course load;
  the parameters can be lowered within OWASP's alternatives without a migration if load tests (NFR-PRF-05) show a
  problem.
- [A deleted account's token stays valid in ticketing and notification for up to 30 minutes] → accepted by
  ADR-005; issue #74 decides whether to close it.
- [Registration reveals whether an email is registered] → accepted for usability (TD-004).
- [The development key is generated in the job, so the CI run does not exercise how production receives its
  key] → production's path is the VM's `.env` (ADR-006), which no GitHub mechanism would test either; a missing
  or invalid key fails startup with a message naming it in every environment (spec scenario).
- [`core.account.deleted` waits in the outbox until FEAT-CORE-07] → notification cannot react before then; no data
  is lost.

## Migration Plan

1. A VM administrator writes a fresh key pair into `/opt/metroisjustabus/.env` on the production VM
   (`python infra/dev_keys.py /opt/metroisjustabus/.env`) before the merge, because the merge deploys production.
2. Merge; the pipeline deploys development with a generated key pair and runs the smoke check, then deploys
   production with the VM's key pair.
3. Run the staff bootstrap command once per environment.

Rollback: redeploy the previous images. There is no schema change, so the previous release runs on the same
database; accounts created meanwhile stay and are served again when the change is redeployed. If key
generation fails in CI, core does not become healthy and the deployment is marked unsuccessful; rerun the job.
On the VM, a bad key leaves core restarting (`restart: unless-stopped`), the `deploy-production` probes fail and
the job rolls back to the last healthy commit (ADR-006); fix the VM's `.env` and rerun the job.
