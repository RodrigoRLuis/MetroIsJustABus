# Proposal

## Why

Web #59 needs an occupancy indication for upcoming and ongoing trips. Ticketing already has the capacity contract, a local trip snapshot model and append-only occupancy storage. Issue #38 turns those into usable reads and updates them from successful boarding validations.

Requirements: FR-OCC-01 (Must), FR-OCC-02 (Must), FR-OCC-03 (Must), FR-OCC-04 (Must), FR-OCC-05 (Should), FR-OCC-06 (Must), FR-OCC-07 (Should), NFR-COM-02 (Must), NFR-COM-05 (Must), NFR-SEC-01 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must)

## What Changes

- Deliver current trip occupancy and staff-only observation history through the existing Ticketing v1 paths. Provide Web with the contract and stable examples first.
- Resolve trip capacity from the local Core snapshot, with bounded backfill on a cache miss. Expose available capacity separately from the boarding estimate.
- Process committed accepted validations asynchronously inside Ticketing. Apply each validation once, preserve historical observations and enforce capacity bounds.
- Confirm the proposed terminal alighting estimate before wiring it into the projector. Use test validations to verify projection independently. Close #38 after a real accepted validation from #37 updates the public read once.

## Capabilities

### New Capabilities

- `occupancy` defines trip occupancy reads, historical observations and asynchronous boarding projection.

### Modified Capabilities

## Impact

Ticketing owns occupancy and consumes the existing Core trip snapshot and events. Web #59 consumes `contracts/openapi/ticketing-v1.yaml`. Core owns scheduled capacity. This change reuses migration 003 and the existing versioned Core contracts. It adds a projection loop within Ticketing, unit, PostgreSQL, contract and deployment smoke tests, and an operating description in `docs/ticketing.md`. Issue #37 supplies committed accepted validations. Passenger UI work stays in #59.
