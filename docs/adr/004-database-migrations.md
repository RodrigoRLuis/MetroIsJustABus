# ADR-004: Database Migrations with yoyo-migrations in a Separate Migrate Step

- Status: Proposed
- Date: 2026-11-28

## Context

Core, ticketing and notification each own a PostgreSQL database (ADR-001, NFR-ARC-04), and each has a
`migrations/001_foundation.sql` file. Nothing applies these files: there is no migration runner, no entry
point and no init mount, so not even the foundation tables exist in a running database. Core is about to
gain its complete schema (change `add-core-schema-and-contracts`, TD-015), and NFR-DEP-08 asks for
migrations that are versioned, automated and compatible with the deployment strategy.

## Decision

- Each backend's migrations are plain SQL files applied by yoyo-migrations (`yoyo apply --batch`). yoyo
  records every applied migration and holds a lock in the database during a run, so a migration runs exactly
  once even when two runs start together. Every migration `NNN_name.sql` has a `NNN_name.rollback.sql`.
- Migrations run in a separate one-off migrate service per backend (`core-migrate`, `ticketing-migrate`,
  `notification-migrate`), using the backend's own image with a different command. Each backend depends on
  its migrate service with `condition: service_completed_successfully`, so it starts only after its
  migrations succeeded.
- Each database has two users: a migration user with DDL rights (`<COMPONENT>_MIGRATION_DATABASE_URL`) and an
  application user with data rights only (`<COMPONENT>_DATABASE_URL`). The application user is created by an
  init script in the database container; migrations grant it data privileges and default privileges for
  future tables.
- Migrations already on `main` are never edited. New migrations do not use `IF NOT EXISTS`, because with
  tracked runs it would only hide a schema that differs from what the migration expects.

## Consequences

- `docker-compose.yml` gains three migrate services and separate database users, and the pipeline's
  deployment check must accept one-off services that have exited with code 0.
- The database init script runs only on an empty volume, so every developer must reset the development
  volumes once (`docker compose down -v`) after this change.
- The decision affects every backend, so the ticketing and notification owners must agree before this ADR
  becomes Accepted.
- A failed migration stops the deployment visibly (the migrate service exits non-zero and the backend never
  starts) instead of showing up as a crash loop.

## Alternatives

- **Own runner in `platform_common`.** Rejected: we would have to write and test the locking and failure
  handling ourselves.
- **Alembic.** Rejected: it expects SQLAlchemy; the components use psycopg directly.
- **Migrating at container start.** Rejected: every replica would migrate, the running app would
  need DDL rights, and a failure would show up as a crash loop instead of a stopped deployment.
