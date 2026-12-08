# Proposal

## Why

Passengers can purchase tickets through #35 and need to consult them in the Web ticket screens in #59. Ticketing also needs a common definition of usable, expired and exhausted tickets before #37 implements boarding validation.

Requirements: FR-TKT-06 (Must), FR-TKT-07 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must), NFR-DAT-03 (Must)

## What Changes

- Implement the passenger ticket list and detail operations already declared in Ticketing v1.
- Return the purchased revision, effective state, remaining journeys and UTC validity window. Keep expired and exhausted tickets visible in the account's history.
- Implement the lifecycle rules for retrieval and calculate valid journey transitions for future validation. Reads leave stored records intact.
- Use the verified passenger account for all lookups. Cover unknown and foreign tickets with the same response.

## Capabilities

### New Capabilities

### Modified Capabilities

- `ticketing` adds passenger ticket retrieval and lifecycle rules.

## Impact

Ticketing owns the endpoints and data. Web #59 consumes the existing response shape in `contracts/openapi/ticketing-v1.yaml` and reviews the state values and retry behaviour. The change reuses migration 003 and the PostgreSQL ticket and purchase records. It adds contract, lifecycle unit and PostgreSQL HTTP tests, plus operational documentation in `docs/ticketing.md`. The #95 blueprint refactor is a prerequisite. Boarding writes and history APIs are handled by #37.
