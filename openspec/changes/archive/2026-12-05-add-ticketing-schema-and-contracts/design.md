## Context

The first two Ticketing migrations establish the trip snapshot, event deduplication and application permissions. Core version 1 defines trips, capacity and access-token claims. Web needs an HTTP contract to develop against.

## Goals / Non-Goals

Deliver database migrations, versioned interfaces and independent verification for #33. Runtime handlers, payment strategy, ticket transitions and passenger alighting policy belong to their feature issues.

## Decisions

### TD-001 — Relate records within the Ticketing database

Refs: NFR-ARC-04, NFR-DEP-08. Add migration 003 with local keys and checks. A ticket type has multiple price and conditions revisions. Each purchase records its account UUID, revision, agreed price in cents and currency, request key and outcome. Each issued ticket references exactly one purchase and its purchased revision through that purchase. Keep purchase keys unique per account and enforce one ticket per purchase. Store validity instants and remaining journeys on the ticket. Validations reference tickets, trip and stop identifiers and the decision instant. Preserve validation history as append-only records. Link occupancy contributions to successful validations with a unique validation reference, and retain trip history. Keep commercial revisions referenced by purchases. Use external account UUIDs and the local trip snapshot for Core data. Cross-database joins would couple migrations and availability.

### Retention in v1 (proposed for review)

Under NFR-DAT-01 and FR-HIS-01, v1 retains ticket types and all revisions for the life of the system, including after deactivation. Purchases and issued tickets remain for the same period after purchase failure, expiry or exhaustion so historical issuance and retries remain traceable. Validation decisions and occupancy observations remain append-only for that period to support trip history. V1 has no scheduled purge for these six tables.

### TD-002 — Publish the web interface before its handlers

Refs: NFR-COM-03, NFR-TST-04. Extend `contracts/openapi/ticketing-v1.yaml` with typed requests, responses, errors and examples. Web uses synchronous REST for reads and immediate decisions. Staff operations live under `/api/v1/admin/`. Account identity comes from the verified token. Require Idempotency-Key for purchases and validations and specify replay and conflict responses. Keep purchase data independent of payment-provider fields until the team records its payment decision. Describing routes only in handler code would leave Web without a contract before implementation.

### TD-003 — Consume existing Core contracts

Refs: NFR-ARC-04, NFR-COM-03, NFR-TST-04. Asynchronous core.trip events maintain the local snapshot using the versioned event envelope and trip schema. Deduplicate event IDs and compare snapshot updated_at before replacing state. Record deduplication and snapshot updates atomically. Use synchronous Core trip backfill only on empty state, a gap or an unknown trip. Preserve the existing validation budget of 250 ms per attempt and two retries after 50 and 100 ms. Known trips remain available during a Core outage. An unavailable backfill returns 503 before ticket consumption. Web consultation uses 200 ms per attempt and one 50 ms backoff for safe retries. Machine-readable contract tests exercise shared trip examples. A synchronous Core lookup on every validation would make boarding depend on Core availability.

## Risks / Trade-offs

- Mark documented routes as planned until the relevant feature passes deployment tests. Contract validation proves the interface description only.
- Exercise migration 003 against empty and populated databases. The prior application can run against the additive schema. Roll application code back first and retain issued records. Exercise destructive down-migration only on disposable databases.
- Publish example records using synthetic IDs. Store UTC instants and avoid copying Core contact records into Ticketing.
