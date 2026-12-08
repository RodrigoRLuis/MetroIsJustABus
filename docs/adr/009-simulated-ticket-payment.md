# ADR-009: Simulated payment for ticket purchases

- Status: Accepted
- Date: 2026-12-07
- Scope: FR-TKT-04, issue #35

## Context

The purchase flow needs a payment decision before ticket issuance. On 2026-12-07, Simão (@simaocampanudo), the Ticketing owner, confirmed that the project team had agreed to simulate payment for this delivery. Rodrigo Luís confirmed the agreement in the [Web review of PR #91](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/91#issuecomment-7498428541).

## Decision

Ticketing simulates approval or decline locally using the price and currency of the selected catalogue revision. An approval permits issuance. A decline leaves a failed purchase and issues zero tickets. The same purchase intent retains its original outcome on retry. Web submits the existing purchase request and collects no payment credentials.

## Consequences

The system moves no money and needs no provider account, network call or payment secrets. The local simulation can participate in the same transaction as the purchase and ticket. A real payment provider would introduce an external side effect and require a separate decision on integration, retries and reconciliation.
