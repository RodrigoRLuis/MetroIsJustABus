## Context

The merged #33 supplies the OpenAPI paths, TypeInput and TicketType, migration 003 and the application-role grants. Ticketing's Flask factory currently registers operational endpoints. Public catalogue reads and staff writes can operate entirely within Ticketing.

## Goals / Non-Goals

Deliver the four contracted endpoints and their acceptance tests. Purchasing, payment, validation, staff catalogue browsing and Web screens have separate scope.

## Decisions

### TD-001 — Publish complete terms atomically

FR-TKT-01, FR-TKT-09. Use the existing ticket_types active flag and ticket_type_revisions for immutable commercial terms. Create the parent and first revision in one transaction. For PUT lock the parent row, compare the submitted fields with the latest revision, append only for changed commercial terms and update availability in the same transaction. Identical replacements return the existing representation. Editing a revision in place would change the terms referenced by existing purchases. Retain all revisions under the v1 retention policy in docs/ticketing.md. Migration 003 remains immutable. An additive migration with matching rollback adds a Ticketing request table keyed by (staff account UUID, idempotency key), storing validated request fields, original 201 response data and a reference to the created type. Retain the record for the life of the type, including deactivation. The previous application can run with the additive schema. Retain records on application rollback.

FR-TKT-01, NFR-COM-06. Authenticate staff and validate input before opening the transaction. Look up the request key; for a new key insert the parent, revision and request record in one transaction. If a concurrent insert wins the unique key, roll back the losing transaction and read the winner in a fresh transaction. Compare validated field values independent of JSON property order. Matching input returns the stored 201 representation even after a later edit or restart. Different input returns 409 IDEMPOTENCY_CONFLICT. A failure before commit leaves neither a partial type nor a consumed key. An in-memory cache would lose replay information on restart.

### TD-002 — Serve the published representations

FR-TKT-01, FR-TKT-02. Use thin Flask handlers, a service for validation and comparison, and repository queries scoped to Ticketing. Join each active parent to its latest revision in one query and return the same fields for list and detail. Preserve the v1 error envelope and correlation ID. Validate the complete TypeInput before persistence, including blank strings, integer ranges supported by PostgreSQL, integer cents, three uppercase currency letters, positive validity and journeys, explicit boolean availability and unknown fields. Specify amount from 0 to 2147483647 cents and validity_minutes and permitted_journeys from 1 to 2147483647 inclusive. Require at least one non-whitespace character in name and conditions. Scope schema edits to catalogue writes and avoid changing other endpoints through shared schemas. The Web owner reviews these stricter input limits and the new required header on POST before rollout. Web must reuse a key for retries of one intent and generate a fresh key for a new creation. A second catalogue representation would duplicate Web mapping. Web requests synchronous answers over the existing REST boundary. Consultation allows 200 ms per attempt and one retry after 50 ms. Surface database unavailability as 503 and avoid automatic retries of POST.

### TD-003 — Verify staff tokens locally

NFR-SEC-01, FR-TKT-01. Use the RS256 verification profile and claims from ADR-005 and contracts/tokens/access-token-v1.schema.json. Verify using JWT_PUBLIC_KEY and a maintained JWT library before business logic. Reject invalid or expired tokens with 401 and the passenger role with 403. Public consultation requires no token. Calling Core per write would introduce an unapproved dependency. Use signed test tokens and controlled time.

## Risks / Trade-offs

Concurrent writes need real PostgreSQL locking tests. Cross-check authenticated HTTP responses against OpenAPI and include a purchase seeded against an old revision to demonstrate historical isolation before purchase handlers exist.
