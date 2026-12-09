# Proposal

## Why

The Web owner needs stable Ticketing interfaces for the staff screens in #61. The passenger ticket routes are scoped to the caller, and the public catalogue omits inactive types. Issues #125 and #90 define the staff reads.

Requirements: FR-TKT-01 (Must), FR-TKT-10 (Should), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-DAT-03 (Must)

## What Changes

- Specify staff-only ticket list and detail operations. Filter by ticket type, owner account, effective state and purchase period. Paginate in a stable order.
- Record the FR-TKT-10 permission in invariant 1. Cross-account ticket consultation is limited to the two read-only staff routes.
- Specify a staff-only catalogue read that includes inactive types and supports filtering by active status.
- Publish examples, role requirements and error responses. Mark the routes planned until a runtime implementation lands.

## Capabilities

### New Capabilities

### Modified Capabilities

- `ticketing` specifies read-only staff ticket consultation and catalogue discovery.

## Impact

Ticketing owns the operations in `contracts/openapi/ticketing-v1.yaml`. Web #61 can build against the request parameters, schemas and examples. Contract tests verify the document without running the routes. The two issues remain open for runtime implementation. Staff ticket cancellation, refunds and other ticket mutations are outside this phase. The existing public catalogue and passenger ticket contract continue to serve their existing consumers.
