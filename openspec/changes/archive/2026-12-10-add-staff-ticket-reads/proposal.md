# Proposal

## Why

Staff need to search and look up issued tickets in the existing Web screen. Issue #125 activates the read-only Ticketing contract approved in #126.

Requirements: FR-TKT-10 (Should), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-DAT-03 (Must)

## What Changes

- Serve the staff ticket list and detail from Ticketing v1.
- Support the contracted filters, descending keyset pagination and effective ticket state.
- Keep cancellation and refunds outside the staff read scope.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ticketing` serves the staff ticket consultation contract.

## Impact

Ticketing owns the reads and data. Web already calls both routes in `contracts/openapi/ticketing-v1.yaml`. Update `docs/ticketing.md` and verify with unit, HTTP contract and PostgreSQL integration tests. No event, migration or deployment configuration changes are required.
