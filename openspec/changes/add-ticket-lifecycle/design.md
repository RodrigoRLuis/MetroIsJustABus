# Design

## Context

Purchase inserts an issued ticket linked to a completed purchase and its immutable catalogue revision. Migration 003 already stores ownership, remaining journeys and validity. The OpenAPI list and detail paths and their response schema are already declared.

## Goals / Non-Goals

- Deliver authenticated, account-scoped retrieval and one reusable lifecycle policy for #36 and #37.
- Keep boarding validation, persisted journey updates and staff history in #37. Keep the Web screens in #59.

## Decisions

### TD-001 Account-scoped synchronous reads

FR-TKT-06, NFR-SEC-01, NFR-COM-05. Use a dedicated ticket retrieval blueprint and verify the passenger token locally before accessing PostgreSQL. Reuse Ticketing's verifier as extracted by #95. Track its replacement through #96 and #88. A ticket service coordinates the repository and evaluates lifecycle state at one instant per request. Scope both queries by the verified account, with the detail query also filtering by ticket UUID, so a foreign and an unknown ticket share a 404 response. Join each ticket to the immutable purchased revision in one query. A token lookup against Core would add an unnecessary dependency.

Web uses synchronous GET calls per `contracts/openapi/ticketing-v1.yaml` because the screen needs a current snapshot. Use the existing consultation profile of 200 ms per attempt and one retry after 50 ms for retryable failures. Ticketing bounds PostgreSQL connection establishment to 2 s and the query to 200 ms. Map dependency failures to 503 and let Web offer a manual refresh after its retry budget. Reads are safe to repeat and require no cross-component transaction. Confirm the status values and failure behaviour with the Web owner for #59.

### TD-002 Effective state from stored facts and UTC time

FR-TKT-07, NFR-DAT-03. Use an injected UTC clock and sample it once per request. Zero journeys means exhausted. Otherwise, reaching the exclusive validity end means expired. An issued ticket with journeys is usable from the inclusive validity start. The domain transition rejects use before validity starts and use of expired or exhausted tickets. It returns an updated ticket lifecycle with one fewer journey and moves the ticket to exhausted when that count reaches zero. The transition has no database side effects. #37 will call it within the transaction that guards the write and records the validation.

An expiry scheduler would require jobs and would leave stale state between runs. Read-time evaluation reuses the existing Ticketing schema, preserves purchased terms and works across midnight and daylight-saving transitions.

## Risks / Trade-offs

The list returns the existing unpaginated array. Order records deterministically by issuance time and ticket UUID. Ticketing retains tickets and purchases under the existing retention policy. The release requires no migration, deployment settings or events. Application rollback leaves ticket and purchase history intact.
