# ADR-012: Staff validation history across accounts

- Status: Accepted
- Date: 2026-12-09
- Scope: FR-VAL-09, FR-ACC-04, NFR-SEC-01, issue #37

## Context

FR-VAL-09 requires staff to consult validation activity by ticket, ticket type, line, trip, stop and period, including aggregate figures. Before this decision, invariant 1 limited cross-account access to the two ticket consultation operations in ADR-010. [Rodrigo agreed in PR #131](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/131#issuecomment-7558237634). Simão confirmed the team's acceptance on 2026-12-09.

## Decision

Permit operational staff to read validation decisions and totals across passenger accounts only through `GET /api/v1/admin/validations`. Ticketing verifies the bearer token and staff role locally before any query. The response exposes validation and trip details already declared in the v1 contract and omits the passenger account ID. Boarding and other passenger operations continue to use the verified passenger as the account scope.

## Alternatives considered

- Scope history to the caller's account. This would prevent staff from obtaining the operational records and figures required by FR-VAL-09.
- Expose only aggregate figures. This would remove the record-level consultation and ticket filter that staff need for operational analysis.
- Add a staff override to passenger operations. This would expand the exception beyond the single read required for staff history.

## Consequences

Invariant 1 names this endpoint. Ticketing tests staff access and passenger rejection through its standard application. The exception grants no write access and adds no Core or Notification call.
