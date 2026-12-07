## Why

Issue #34 makes the ticket catalogue usable before purchases are introduced. Staff need to publish commercial terms, and passengers need to see the current offer.
Requirements: FR-TKT-01 (Must), FR-TKT-02 (Must), FR-TKT-09 (Should), NFR-SEC-01 (Must), NFR-COM-06 (Must)

## What Changes

Implement the four ticket type operations already specified by #33. Staff can create, revise and deactivate a type. Public reads return active types with their current terms. Preserve historical revisions referenced by purchases. Require a staff-scoped Idempotency-Key on creation. Replay the original response after a lost reply. Reject invalid configurations and roll back interrupted writes.

## Capabilities

### Modified Capabilities

- `ticketing` gains runtime catalogue reads and staff management.

## Impact

Ticketing owns handlers, services, repositories and PostgreSQL data. Web consumes the existing shapes in `contracts/openapi/ticketing-v1.yaml`. Core supplies the existing token contract. Update operation documentation, `docs/ticketing.md`, unit, contract, PostgreSQL integration and HTTP acceptance tests. Keep migration 003 intact. Add a versioned Ticketing migration for creation request records. Coordinate the new required POST header, input bounds and failure responses with the Web owner before merge. No new event or communication path is needed.
