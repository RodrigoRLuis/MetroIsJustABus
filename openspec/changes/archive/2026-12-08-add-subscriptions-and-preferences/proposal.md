# Proposal

## Why

Notification exposes only `/health` and `/version`. Passengers cannot say which lines, stops or trips they care
about, or which kinds of change they want to hear about. Every later notification feature (#43 matching, #44
delivery, #60 web screens) needs these subscriptions and preferences first, and they depend on nothing that is
still open. This change implements issue #41 (FEAT-NOT-02).

Requirements: FR-SUB-01 (Must), FR-SUB-02 (Must), FR-SUB-03 (Must), NFR-SEC-01 (Must), NFR-SEC-08 (Must),
NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-DAT-01 (Must), NFR-DEP-08 (Should)

FR-SUB-03 is implemented with the wording of the change `adopt-in-app-notifications` (ADR-007, team decision in
issue #73), which merged in #80: preferences hold the types of events of interest and no channels, as
`requirements.md` on `main` now says.

## What Changes

- Passenger endpoints in notification, all requiring a valid access token with role `passenger`:
  - `POST /api/v1/subscriptions`: subscribe to a line, a stop or a trip, identified by its core id.
  - `GET /api/v1/subscriptions`: list the passenger's own subscriptions.
  - `PATCH /api/v1/subscriptions/{subscription_id}`: pause or resume a subscription (`active`).
  - `DELETE /api/v1/subscriptions/{subscription_id}`: remove a subscription.
  - `GET` and `PUT /api/v1/notification-preferences`: read and replace the types of events of interest
    (`delay`, `cancellation`, `diversion`, `schedule_change`). All four types apply until the passenger sets
    preferences.
- One subscription per passenger and target, enforced by a database constraint. A repeated or concurrent
  subscribe answers `409 SUBSCRIPTION_ALREADY_EXISTS`. At most 100 subscriptions per passenger
  (`422 SUBSCRIPTION_LIMIT_REACHED`).
- Another passenger's subscription is answered exactly like a missing one (`404 SUBSCRIPTION_NOT_FOUND`).
- Access tokens are verified locally with the RS256 public key (ADR-005): missing or invalid token
  `401 AUTHENTICATION_REQUIRED`, role `staff` `403 FORBIDDEN`. The verifier is core's shared
  `platform_common/auth.py` (#83), which core and ticketing use too.
- An unreachable notification database answers `503 DEPENDENCY_UNAVAILABLE`.
- Migration `003_subscriptions` adds the tables `subscriptions` and `notification_preferences`.
- `contracts/openapi/notification-v1.yaml` describes the six operations, with contract tests.

## Capabilities

### New Capabilities

- `subscriptions`: passengers' subscriptions to lines, stops and trips, and their notification preferences,
  scoped to the authenticated account (FR-SUB). Time windows (FR-SUB-04, #46) will extend it later.

### Modified Capabilities

None. `platform-foundation` already requires owned persistence and versioned contracts. This change adds
tables and endpoints under those rules without changing them.

## Impact

- **notification** (owner of `subscriptions`): new package `notification/subscriptions/` (handler, service,
  repository), `create_app` wiring, migration `notification/migrations/003_subscriptions.sql` with its
  rollback, `PyJWT[crypto]` in `notification/requirements.txt`, unit and integration tests.
- **shared** (`shared/platform_common/`): a database `connect` with timeouts in `db.py`. Additive; core and
  ticketing behaviour does not change. Token verification uses core's `auth.py` from #83 (design TD-008).
- **web**: no change now. #60 builds the subscription and preference screens on this contract.
- **core**, **ticketing**: no change. Core issues tokens at login (#83); notification verifies them locally with
  the configured public key. Notification does not call core and does not check that a line, stop or trip id exists
  in core (design TD-005).
- **contracts/**: `contracts/openapi/notification-v1.yaml` moves to OpenAPI 3.1.0 and gains the six
  operations. No event or token schema changes.
- **Events**: none produced or consumed. Removing subscriptions and preferences on `core.account.deleted`
  (ADR-007) belongs to the consumer feature #42.
- **Migrations**: `003_subscriptions`, additive. The previous release keeps working against it.
- **Tests**: unit tests (validation, token rules, service rules), integration tests against a real PostgreSQL
  (endpoints, constraints, concurrency, migrations), contract tests (`tests/test_contracts.py`,
  `testsupport/contracts.py` generalised beyond core), and `testsupport/tokens.py`, which signs RS256 test
  tokens with a key pair generated per test run.
- **CI**: the backend job also installs `notification/requirements.txt`, because notification tests now
  import PyJWT.
- **Deployment configuration**: `notification/Dockerfile` starts the app as a module (`python -m
  notification.app`, `PYTHONPATH=/app/shared:/app`), as `core/Dockerfile` does, so the app can import its own
  package. Compose already passes `JWT_PUBLIC_KEY` and `NOTIFICATION_DATABASE_URL` to notification, and
  `notification-migrate` applies the new migration. Without a valid `JWT_PUBLIC_KEY`, notification does not
  start; CI's deployment generates a throwaway key pair (ADR-008).
- **Documents**: `docs/notification.md` (endpoints, event types of interest, data retention),
  `contracts/README.md` (notification row).
