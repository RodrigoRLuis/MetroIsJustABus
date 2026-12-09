# ADR-010: Staff ticket consultation across accounts

- Status: Proposed
- Date: 2026-12-09
- Scope: FR-TKT-10, FR-ACC-04, NFR-SEC-01, issue #125

## Context

FR-TKT-10 requires staff to consult tickets owned by passengers. Invariant 1 scopes access to tickets, validations, subscriptions and notifications to the authenticated account.

## Decision

Allow cross-account ticket consultation only through `GET /api/v1/admin/tickets` and `GET /api/v1/admin/tickets/{ticket_id}`. Ticketing verifies the bearer token and staff role locally before any lookup. Access to tickets through other routes, and access to validations, subscriptions and notifications, stay scoped to the authenticated account.

## Alternatives considered

- Scope all ticket reads to the authenticated account. Staff would be unable to find passenger tickets under FR-TKT-10.
- Add a staff override to the passenger routes. That would make ownership checks depend on the caller's role within the same route. Dedicated admin routes make the access rule explicit.

## Consequences

The exception grants read-only access. Ticket mutations require their own authorization decision. [PR #126](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126) defines the contract. Issue #125 covers runtime enforcement and tests for staff access, passenger rejection and passenger ownership.
