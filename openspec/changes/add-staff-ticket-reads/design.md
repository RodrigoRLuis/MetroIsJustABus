# Design

## Context

The contract from #126 and the staff Web client already exist. Ticketing stores purchases, tickets and the purchased revision in one database. ADR-010 authorizes cross-account reads through the two staff routes.

## Goals / Non-Goals

Implement staff search and detail for #125. Ticket mutations and staff catalogue discovery are separate.

## Decisions

### TD-001 Add read-only staff ticket routes

FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05. Verify staff tokens locally before parsing or accessing storage. Use the existing ticket representation and add the owner UUID and UTC purchase time. Extending passenger routes with conditional ownership would change their access rules and expose staff fields through an established interface.

Web uses the existing synchronous consultation calls in `contracts/openapi/ticketing-v1.yaml` with a 200 ms attempt and one retry after 50 ms for retryable failures. Ticketing keeps the existing two-second connection and 200 ms statement limits and returns 503 on storage failure. Repeated reads do not mutate data and need no idempotency key or cross-component transaction. Ticketing owns the existing rows, schema and retention policy.

### TD-002 Apply filters before descending keyset pagination

FR-TKT-10, NFR-COM-03, NFR-DAT-03. Canonicalize UUIDs and UTC timestamps and bind the cursor to all filters and the effective page limit. Fetch one extra row ordered by purchase time and ticket UUID descending. Offset pagination can skip or repeat rows when new purchases arrive. Filtering a page after retrieval would omit matches and produce incomplete pages. Filter on the effective state in PostgreSQL at one request instant and verify parity with the passenger lifecycle, including exhaustion before expiry.

## Risks / Trade-offs

Later pages use the current ticket state at the time of each request. The cursor identifies a position without freezing mutable ticket data. Redeploying the previous Ticketing image restores the existing Web fallback without data changes.
