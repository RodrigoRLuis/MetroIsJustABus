## Why

With the catalogue delivered in #34, registered passengers need to buy an available ticket type at its published price. Issue #35 introduces the simulated payment decision recorded in ADR-008.

Requirements: FR-TKT-03 (Must), FR-TKT-04 (Must), FR-TKT-05 (Must), FR-TKT-08 (Must), NFR-SEC-01 (Must), NFR-REL-01 (Must)

## What Changes

- Activate the contracted purchase endpoint, verify the passenger and record the purchased revision, amount and outcome.
- Issue one ticket on approval. Persist declines so an identical retry receives the original decision.
- Protect parallel purchases and lost responses with the account-scoped idempotency key.

## Capabilities

### Modified Capabilities

- `ticketing` gains passenger purchase and issuance behaviour.

## Impact

Ticketing owns payment simulation and PostgreSQL records. Web (#59) consumes the existing POST in `contracts/openapi/ticketing-v1.yaml` and needs a documented decline example. The contract, service, repository, unit tests, real PostgreSQL and HTTP acceptance tests, and `docs/ticketing.md` change. A simulator setting needs Compose and example environment documentation. Migration 003 supplies the purchase and ticket tables. Ticket retrieval and subsequent lifecycle transitions belong to #36.
