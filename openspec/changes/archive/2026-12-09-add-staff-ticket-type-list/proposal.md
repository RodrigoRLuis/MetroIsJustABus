# Proposal

## Why

Staff need to find inactive ticket types and their IDs before they can reactivate them. The staff screen already consumes the catalogue contract agreed in #126, and issue #90 adds the corresponding Ticketing operation.

Requirements: FR-TKT-01 (Must), FR-TKT-02 (Must), FR-TKT-10 (Should), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must)

## What Changes

- Serve the staff ticket type list with an optional availability filter, stable UUID ordering and the latest revision when one exists.
- Enforce staff authentication and keep the public catalogue scoped to available types.
- Activate the existing operation in the Ticketing v1 contract.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ticketing` enables staff ticket type discovery.

## Impact

Ticketing owns the operation and stores all required data in the existing catalogue tables. Web already calls the operation in `contracts/openapi/ticketing-v1.yaml`. Update `docs/ticketing.md` and verify the operation with contract tests, HTTP tests and integration tests against PostgreSQL. There are no event, migration or deployment configuration changes.
