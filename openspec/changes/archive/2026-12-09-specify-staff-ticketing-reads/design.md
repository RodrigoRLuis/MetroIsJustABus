# Design

## Context

The public catalogue lists available types. Staff can already update a type if they know its UUID. Ticketing stores purchases and tickets with account IDs, historical type revisions and UTC timestamps.

## Goals / Non-Goals

- Give Web #61 versioned read contracts and examples before runtime work.
- Keep ticket mutations, refund and cancellation outside this change. Runtime handlers, authorization enforcement and PostgreSQL tests belong to #125 and #90.

## Decisions

### TD-001 Staff ticket consultation

FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03. Specify GET collection and detail paths under `/api/v1/admin/tickets`, with a locally verified Core staff bearer token. Invariant 1 scopes cross-account staff permission to these two read-only paths. Passenger routes enforce ownership. The response exposes the owner UUID and purchased revision alongside the existing ticket fields.

Keeping all reads scoped to the caller would prevent staff consultation under FR-TKT-10. Adding a staff override on passenger routes would introduce role-dependent ownership rules on those routes. Dedicated staff routes keep the permission explicit and independently testable. [ADR-010](../../../../docs/adr/010-staff-ticket-consultation.md) records the project-wide decision for review.

Use the same opaque cursor pattern as Core trip reads. Sort by `purchased_at DESC, ticket_id DESC`. A cursor only applies to its original filters and limit. A mismatch returns 400 INVALID_INPUT, and Web omits the cursor when changing the query. Return null on the last page. Apply `from` and `until` to purchase time as inclusive and exclusive UTC instants. Lisbon's repeated 01:30 at the October clock change can represent two distinct valid bounds. The `state` filter matches the response field and its effective lifecycle values. A malformed filter or `until <= from` returns 400 INVALID_INPUT. This follows the input validation convention and the existing occupancy history contract. An unknown detail is 404.

### TD-002 Staff catalogue discovery

FR-TKT-01, FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05. Add a staff-only GET alongside the existing POST under `/api/v1/admin/ticket-types`. List all types in ascending UUID order unless `active` filters the result. Reuse the `TicketType` schema for published types. A type without a published revision carries the ID, active flag and a null revision so staff can still update it. Extending the public list would expose inactive types to passengers.

### TD-003 Web integration and availability

FR-ACC-04, NFR-COM-03, NFR-COM-05. Web calls the three synchronous reads in `contracts/openapi/ticketing-v1.yaml` because staff need the result on screen. Use the existing consultation profile of 200 ms per attempt and one retry after 50 ms for retryable failures. The contract returns 503 when storage is unavailable. Web can retry manually after the budget. Repeated reads do not change state and need no idempotency key or cross-component transaction. Ticketing owns the existing data and schema. This change adds no migrations or retention policy changes.

## Risks / Trade-offs

The new operations are explicitly planned. Web can build and test using the examples. Runtime rollout and validation against a deployed Ticketing service will follow the implementation issues. Offset time filters are compared as instants, including around local clock changes.
