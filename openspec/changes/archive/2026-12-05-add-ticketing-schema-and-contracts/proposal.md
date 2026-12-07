## Why

Issue #33 gives Web and Ticketing a common interface and gives the subsequent ticketing features a durable data model. Core already publishes the trip and access-token contracts that Ticketing consumes.

Requirements: NFR-ARC-04 (Must), NFR-COM-03 (Must), NFR-DEP-08 (Should), NFR-TST-04 (Must)

## What Changes

- Specify v1 operations for ticket types, purchases, owned tickets, validations, staff history and trip occupancy.
- Introduce versioned PostgreSQL migrations covering these resources and document ownership, constraints and lifecycle.
- Verify API documents and exercise migrations against real PostgreSQL. Runtime business operations belong to issues #34–#38.

## Capabilities

### New Capabilities

- `ticketing` provides the persistent ticketing data model and its versioned interfaces.

### Modified Capabilities

None.

## Impact

Ticketing owns the migration and `contracts/openapi/ticketing-v1.yaml`. Web consumes that API. Core supplies the existing trip snapshot, trip events and JWT claims. Update Ticketing documentation, contract tests and database integration tests. The existing ticketing-migrate deployment step applies the migration.
