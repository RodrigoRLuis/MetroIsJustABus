# ticketing Specification

## Purpose
Define the durable records owned by Ticketing and the interface used by Web to access those records.

## Requirements

### Requirement: Ticketing persistence boundary

Ticketing SHALL create its domain tables through an additive, versioned migration in its own database, preserving existing trip snapshots and processed event identifiers.
Implements: NFR-ARC-04, NFR-DEP-08

#### Scenario: Upgrade an existing installation
- **GIVEN** a Ticketing database containing a trip snapshot and a processed event
- **WHEN** migrations run twice
- **THEN** the existing rows survive and each migration is recorded once.

#### Scenario: Duplicate purchase issuance
- **WHEN** two transactions attempt to link different tickets to one purchase
- **THEN** at most one ticket commits.

#### Scenario: Invalid reference
- **WHEN** an issued ticket references a missing local type revision
- **THEN** PostgreSQL rejects the write.

### Requirement: Versioned Ticketing interfaces

The repository SHALL provide a machine-readable v1 Ticketing API for consulting and managing ticket types, purchasing and consulting tickets, validating tickets, reading validation history and consulting occupancy, with independently verifiable examples and references to the Core interfaces consumed.
Implements: NFR-COM-03, NFR-TST-04, NFR-ARC-04

#### Scenario: Web consumes the interface
- **WHEN** the contract suite resolves the OpenAPI schemas and checks operation examples
- **THEN** each documented success and error example matches the corresponding response schema.

#### Scenario: Access restrictions are explicit
- **WHEN** a client inspects staff and passenger-specific operations
- **THEN** the contract requires bearer authentication, declares 401 for a missing token, 403 for staff role violations and scopes passenger data to the verified subject.

#### Scenario: Retried request
- **WHEN** a client consults the purchase or validation contract
- **THEN** the required idempotency key and the response to an identical retry are documented.

#### Scenario: Trip backfill fails
- **WHEN** validation needs an unknown trip and Core cannot be reached within the backfill budget
- **THEN** the contract specifies a 503 dependency error and no consumed journey.
