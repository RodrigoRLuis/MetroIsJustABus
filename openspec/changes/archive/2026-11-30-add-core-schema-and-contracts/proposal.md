# Proposal

## Why

Every other component builds on core's data and interfaces, but core today has only an `outbox_events` table, a
contract with health, version and an untyped trip endpoint, and an event envelope with an untyped `data` field.
No migration is ever applied, so not even the foundation tables exist in a running database. This change
(FEAT-CORE-01, issue #48) defines the complete core schema, applies migrations automatically, and publishes the
full core HTTP, event and token contracts first, so that ticketing, notification and web can build against
stable interfaces while the core features (FEAT-CORE-02 to FEAT-CORE-08) implement the behaviour behind them.

Requirements: NFR-ARC-04 (Must), NFR-COM-03 (Must), NFR-DEP-08 (Should), NFR-SEC-01 (Must)

## What Changes

- Add versioned core migrations that create the tables for accounts, stops, lines and their stop sequence,
  schedules and template trips, materialised trips and their stop times, and disruptions with their scope.
  Uniqueness and consistency rules that the database can express are database constraints.
- Introduce yoyo-migrations as the migration runner for core, ticketing and notification, run as a separate
  one-off migrate step before each backend starts, with a migration database user separate from the
  application user. Existing `001_foundation.sql` files move under the runner.
- Extend `contracts/openapi/core-v1.yaml` with every core endpoint (accounts and login, network, schedules,
  timetable, trips, next departures, disruptions including a side-effect-free impact preview, staff endpoints
  under `/api/v1/admin/`). Only the trip read endpoints are implemented in this change; the other endpoints
  are implemented by the feature that owns them.
- Define a JSON Schema per core event type in `contracts/events/` (stop, line, schedule, trip, disruption and
  account events), with trip events carrying a full Trip snapshot shared with the trip endpoints.
- Define the token contract: JWT signed by core with a private key, verified by every backend with a public
  key supplied through configuration; claims, algorithm and the login endpoint are specified.
- Bind each consumer queue only to the event types its consumer needs, instead of all core events.
- **BREAKING** (internal, coordinated in this change): ticketing backfill moves from
  `/internal/v1/trips/{trip_id}` to the public `/api/v1/trips` endpoints.
- Add contract tests that validate the contract documents and their examples, the implemented trip endpoints
  against the Trip schema, and a ticketing-side consumer test of the Trip schema.

## Capabilities

### New Capabilities

None. The domain behaviour these tables and contracts support (schedule resolution, trip generation,
disruption effects, authentication) is specified by the feature changes that implement it, following the
decisions recorded in this change's design.

### Modified Capabilities

- `platform-foundation`: "Owned persistence" gains automated, tracked, apply-once migrations run as a separate
  step with separate migration and application database users; "Versioned contracts and allowed communication"
  gains per-event-type schemas, the token contract, per-consumer event routing and the core contract scope;
  "Resilient remote communication" changes the ticketing backfill source to the public trip endpoints.

## Impact

- **core** (owner of all new tables, contracts and events): migrations `002` onward, trip read endpoints
  (handler, service, repository), event publisher queue bindings in `core/messaging.py`, migrate entry point.
- **ticketing**: `ticketing/backfill.py` path change to `/api/v1/trips`, consumer contract test for the Trip
  schema, queue binding to trip events, migrate step and runner format for `001_foundation.sql`. Needs the
  ticketing owner's approval.
- **notification**: queue binding to disruption, trip-change, network and account events only, migrate step
  and runner format for `001_foundation.sql`. Needs the notification owner's approval.
- **web**: no code change; consumes the extended core contract.
- **contracts/**: `openapi/core-v1.yaml` extended; `events/core-event-v1.schema.json` envelope kept and
  per-event-type schemas added; token claims schema added.
- **Events**: `core.stop.*`, `core.line.*`, `core.schedule.*`, `core.trip.*`, `core.disruption.*`,
  `core.account.deleted` (schemas only; publishing is FEAT-CORE-07).
- **Deployment configuration**: `docker-compose.yml` gains `core-migrate`, `ticketing-migrate` and
  `notification-migrate` one-off services and separate database users; `.env.example` gains migration database
  URLs and JWT key variables; `.github/workflows/ci-cd.yml` deployment check must tolerate completed one-off
  services.
- **Dependencies**: `yoyo-migrations` in each backend's `requirements.txt`; a JWT library in core.
- **Tests**: integration tests for migrations on an empty database, apply-once and database constraints;
  contract tests for documents, examples and trip endpoints; ticketing consumer contract test.
- **Documents**: ADR-003 (database migrations: yoyo-migrations and the separate migrate step) and ADR-004 (token
  signing) in `docs/adr/`, both Proposed until the ticketing and notification owners approve; README update for
  running migrations.
- **Outside this change**: issue #48 acceptance criterion on contract tests to be reworded to "validate the
  contract documents"; notification channels and contact data postponed to a team issue.
