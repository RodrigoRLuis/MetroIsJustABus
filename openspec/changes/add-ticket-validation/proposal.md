# Proposal

## Why

Ticketing issues tickets and projects committed boardings into occupancy, but passengers cannot yet validate a ticket and staff cannot consult validation activity. Issue #37 supplies both interfaces and the boarding record needed to verify the existing projection in #38.

Requirements: FR-VAL-01 (Must), FR-VAL-02 (Must), FR-VAL-03 (Should), FR-VAL-04 (Must), FR-VAL-05 (Must), FR-VAL-06 (Must), FR-VAL-07 (Must), FR-VAL-08 (Could), FR-VAL-09 (Must), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-REL-01 (Must), NFR-REL-03 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-ARC-04 (Must).

## What Changes

- Implement passenger boarding validation using the purchased revision, ticket lifecycle, trip snapshot and existing validation ledger. Record accepted and ticket-rule rejected decisions with safe retries and atomic journey consumption.
- Validate boarding against served stops and active diversion alternatives. Reuse the local Core trip snapshot and the existing backfill for a missing trip.
- Implement paginated staff validation history using the existing filters, with totals for all matching records. Review the narrow staff read exception to invariant 1 before exposing this interface.
- Verify that the existing occupancy worker projects an accepted boarding once. Capacity refresh and alighting remain in #38.

## Capabilities

### New Capabilities

- `ticket-validation` — passenger boarding decisions, durable validation records and authorized staff history.

### Modified Capabilities

None.

## Impact

Ticketing owns writes and history in PostgreSQL and publishes the interface in `contracts/openapi/ticketing-v1.yaml`. Core remains the owner of the local-copy source described by `contracts/schemas/trip-v1.schema.json`. Web can consume the versioned API. The plan includes contract, unit and PostgreSQL integration tests, including the occupancy worker. Migration `005_validation_submitted_at` adds a nullable submitted timestamp to the existing validation table. The staff access decision will be reflected in `openspec/config.yaml` after ADR-012 is accepted (task 3.1). No new service, event or deployment topology is planned.
