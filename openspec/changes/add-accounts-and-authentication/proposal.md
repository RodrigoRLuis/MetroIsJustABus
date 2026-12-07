# Proposal

## Why

Core's account endpoints and the access token are specified (`core-v1.yaml`, ADR-005) but none is implemented,
so no passenger can register or log in and no endpoint enforces authentication: NFR-SEC-01 enforcement was
deferred from `add-core-schema-and-contracts` to this feature (FEAT-CORE-02, issue #49). Every other component
is waiting on it: web needs login, ticketing needs a passenger token to sell tickets, notification needs one for
subscriptions, and every staff endpoint of core's later features needs the role check. Doing it now puts one
shared token check in place before those features start.

Following issue #73 (in-app notifications only), accounts hold no contact data and the profile is the display
name only; FR-ACC-03's wording was edited under #73.

Requirements: FR-ACC-01 (Must), FR-ACC-02 (Must), FR-ACC-03 (Must), FR-ACC-04 (Must), FR-ACC-05 (Could),
NFR-SEC-01 (Must), NFR-SEC-02 (Must), NFR-SEC-06 (Must)

## What Changes

- Implement passenger registration (`POST /api/v1/accounts`), login issuing the RS256 access token
  (`POST /api/v1/sessions`), and reading and updating one's own profile (`GET` and `PATCH /api/v1/accounts/me`).
- Implement account deletion (`DELETE /api/v1/accounts/me`): personal fields are cleared, the id is kept, and
  `core.account.deleted` is appended to the outbox in the same transaction. Only passengers can delete their
  account; staff get `403 FORBIDDEN`. The event stays in the outbox until the relay is delivered with
  FEAT-CORE-07.
- Store passwords as argon2id hashes; never log passwords or tokens.
- Add a shared token check (`platform_common.auth`) that verifies the access token and an optional required
  role before any business logic. Core uses it now; ticketing and notification adopt it in their own features.
- Add an idempotent command that creates the first staff account from credentials injected as secrets, since
  staff cannot self-register. It refuses the `.env.example` placeholder password.
- Core refuses to start when `JWT_PRIVATE_KEY` is missing or is not a valid RSA private key.
- The CI development deployment generates a throwaway `JWT_PRIVATE_KEY` and `JWT_PUBLIC_KEY` pair in each run
  instead of using the placeholders in `.env.example`; the stack is torn down at the end, so nothing needs to be
  stored. Production on the VM (ADR-006) keeps its secrets in the VM's git-ignored `.env`. After the health probes, a smoke check registers a
  passenger, logs in and reads the profile. Where each environment keeps its secrets is recorded in a new ADR.
- Contract: the five account and session operations are marked implemented; `DELETE /api/v1/accounts/me` gains
  the `403 FORBIDDEN` response (additive, backward-compatible).
- Out of scope: rejecting a deleted account's token in ticketing and notification (issue #74), rate limiting of
  login attempts, refresh tokens, staff management endpoints.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `accounts`: gains core's server-side rules: passenger registration, login and the access token, own profile,
  account deletion, password storage, the token and staff role check every backend applies, and creation of the
  first staff account (FR-ACC). The existing web requirements stay unchanged. The main spec's Purpose, which
  says "in the web application" only, is updated by hand in the archive commit.

- `delivery-pipeline`: "Development Environment Deployment and Validation" gains that the development deployment
  runs with a key pair generated for that deployment, never with key material from the repository.

## Impact

- **core** (owner of `accounts`): new `core/accounts/` module (handler, service, repository, password hashing,
  token issuing), staff bootstrap command, key loading at startup in `core/app.py`. No migration: the `accounts`
  table exists since migration `003_accounts.sql`.
- **shared**: new `shared/platform_common/auth.py`, used by core now and by ticketing and notification later.
  Ticketing's and notification's owners approve it as code they will run. Open PR #81 adds a conflicting
  `auth.py`; as agreed with notification's owner on PR #83, notification moves to this module after it merges.
- **ticketing, notification**: no code change in this change. They already receive `JWT_PUBLIC_KEY`.
- **web**: no code change; the login and account screens (FEAT-WEB-02, #57) can build against the implemented
  endpoints.
- **contracts/**: `openapi/core-v1.yaml` (`x-implemented: true` on five operations, `403` on account deletion).
  Token claims schema and `core.account.deleted` schema unchanged.
- **Events**: `core.account.deleted` is written to the outbox (publishing starts with the relay in FEAT-CORE-07).
- **Dependencies**: `PyJWT[crypto]`, `argon2-cffi` and `cryptography` in `core/requirements.txt`. Ticketing and notification add
  `PyJWT[crypto]` to their own `requirements.txt` when they adopt the shared token check.
- **Deployment configuration**: `.github/workflows/ci-cd.yml` deploy job generates its key pair in a first
  step; `.env.example` gains `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD` placeholders. No GitHub
  setup is needed.
- **Tests**: unit tests for the account service, password hashing and the token check; integration tests for the
  account endpoints against PostgreSQL; contract tests of responses against `core-v1.yaml` and of issued tokens
  against the claims schema.
- **Documents**: new ADR on deployment secrets per environment (next free number, Proposed); README (first staff account, keys per environment); ADR-005 marked Accepted, since this change
  implements it and notification's owner agreed on PR #83 (ticketing's owner can still object before merge), issue #74 stays the place for the cross-service handling of deleted accounts.
