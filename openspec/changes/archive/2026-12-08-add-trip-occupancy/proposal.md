# Proposal

## Why

Web #59 needs an occupancy indication for upcoming and ongoing trips. Ticketing already has the capacity contract, a local trip snapshot model and append-only occupancy storage. The first phase of #38 provides the reads and projects committed accepted validation records.

Requirements: FR-OCC-01 (Must), FR-OCC-02 (Must), FR-OCC-03 (Must), FR-OCC-04 (Must), FR-OCC-05 (Should), FR-OCC-06 (Must), NFR-COM-02 (Must), NFR-COM-05 (Must), NFR-SEC-01 (Must), NFR-DAT-01 (Must)

## What Changes

- Deliver current trip occupancy and staff-only observation history through the existing Ticketing v1 paths. Provide Web with the contract and stable examples first.
- Resolve trip capacity from the local Core snapshot, with bounded backfill on a cache miss. Expose available capacity separately from the boarding estimate.
- Process committed accepted validations asynchronously inside Ticketing. Apply each validation once, preserve historical observations and enforce capacity bounds.
- Verify projection independently with committed test validations.

## Capabilities

### New Capabilities

- `occupancy` defines trip occupancy reads, historical observations and asynchronous boarding projection.

### Modified Capabilities

## Impact

Ticketing owns occupancy and uses the existing Core trip snapshot HTTP contract. Web #59 consumes `contracts/openapi/ticketing-v1.yaml`. Core owns scheduled capacity. This phase reuses migration 003 and adds a projection loop within Ticketing, unit, PostgreSQL and contract tests, and an operating description in `docs/ticketing.md`. The #38 follow-up covers broker-driven capacity refresh, the terminal alighting rule and end-to-end verification with a committed boarding from #37. Passenger UI work stays in #59.
