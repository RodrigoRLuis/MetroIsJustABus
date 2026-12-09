# Design

## Context

The contract from #126 distinguishes active status from revision availability. The staff screen already calls the planned operation. Ticketing owns the catalogue and its revisions.

## Goals / Non-Goals

Serve the agreed catalogue contract for #90. Staff ticket lookup from #125 and catalogue-wide connection budget changes from #89 are separate.

## Decisions

### TD-001 Add a dedicated staff catalogue read

FR-TKT-01, FR-TKT-02, FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05. Use the existing local staff token verification before processing an optional boolean filter. Reuse the latest-revision query with a left lateral join for staff. This exposes types without revisions without broadening the public inner join. Extending the public route with a status switch would mix access rules and fail to preserve the existing public contract.

Web calls `contracts/openapi/ticketing-v1.yaml` synchronously to populate the staff screen. It keeps the existing consultation client budget of 200 ms per attempt and one retry after 50 ms for retryable failures. Ticketing uses the existing catalogue connection timeout of two seconds and SQL timeout of 200 ms, and responds with 503 on a storage failure. Repeated reads have no side effects and need no idempotency key or cross-component transaction. Ticketing reads existing rows without migration or retention changes.

## Risks / Trade-offs

The Web request can time out before the database connection budget expires. Changing that budget is tracked in #89. Redeploying the previous Ticketing image restores the existing Web fallback while leaving catalogue data intact.
