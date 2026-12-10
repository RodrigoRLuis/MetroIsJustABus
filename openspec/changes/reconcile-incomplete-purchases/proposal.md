# Reconcile incomplete purchases

## Why

An incomplete purchase keeps the passenger's original intent blocked indefinitely. Issue #170 defines an operator-led exit for exceptional records while preserving purchase idempotency.

Requirements: FR-TKT-05 (Must), NFR-COM-06 (Must), NFR-REL-01 (Must)

## What Changes

- Let an authorised Ticketing deployment operator inspect unresolved purchases and record a definitive cancellation after verifying that no ticket was issued and no payment was taken.
- Return distinguishable outcomes for an unresolved purchase and a recorded cancellation when the original intent is retried.
- Explain both outcomes in Web and release the saved intent only after a definitive result.

## Capabilities

### Modified Capabilities

- `ticketing` gains manual reconciliation and passenger feedback for incomplete purchases.

## Impact

- Ticketing owns the operator command, cancellation records, a PostgreSQL migration, and purchase replay.
- Web consumes new codes on the existing purchase endpoint in `contracts/openapi/ticketing-v1.yaml`.
- Add contract, PostgreSQL integration and Web tests. Update the operational instructions in `docs/ticketing.md`.
- The existing Ticketing migration container provides the operator entry point. HTTP routes and event topology stay unchanged.
