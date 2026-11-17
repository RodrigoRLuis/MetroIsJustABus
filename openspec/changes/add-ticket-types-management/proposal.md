# Proposal

## Why

The Ticketing Service currently exposes only foundation endpoints, so staff cannot define ticket types and passengers cannot consult their terms. This change plans the GitHub sub-issue **Ticketing: Ticket Types Management**, under [parent #24](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/24), with immutable terms prepared for future ticket issuance; the sub-issue number/body could not be verified because the GitHub connector denied repository access.

Requirements: FR-TKT-01 (Must), FR-TKT-02 (Must), FR-TKT-09 (Should), FR-ACC-02 (Must), FR-ACC-04 (Must), NFR-ARC-04 (Must), NFR-COM-03 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-REL-04 (Must), NFR-SEC-01 (Must), NFR-SEC-08 (Must), NFR-OBS-03 (Should), NFR-TST-01 (Must), NFR-TST-02 (Must), NFR-TST-03 (Must), NFR-TST-04 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must), NFR-DEP-08 (Should), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-MNT-01 (Must)

## What Changes

- Add ticket type creation, replacement updates, deactivation/reactivation and staff consultation under `/api/v1/admin/ticket-types`; add passenger list/detail consultation under `/api/v1/ticket-types`.
- Define integer-cent prices with currency, validity, conditions of use and permitted journey counts. Review assumptions: consultation is public; validity is a positive elapsed duration; availability is an explicit active flag; maintenance uses deactivation, with no hard delete.
- Keep immutable ticket type revisions and protect updates with an expected revision. Future issuance must pin a revision; this change does not create tickets or claim end-to-end delivery of FR-TKT-09 before issuance exists.
- Require ticketing-local JWT verification and staff role checks. Agree the verification profile with the Core Backend owner before implementing authentication; no guessed issuer, audience, algorithm, keys, claim names or environment settings.
- Extend the Ticketing OpenAPI contract and its contract tests before endpoint implementation. Add strict input validation, stable error codes, correlation IDs and safe creation retries.
- Add additive PostgreSQL migrations, a ticketing-local migration runner, and unit, real-container integration, HTTP contract and deployed-API acceptance tests with requirement IDs.
- Exclude purchasing, payments, ticket validation, occupancy, frontend screens, new service communication paths and shared CI/CD pipeline changes. This request writes planning artifacts only.

## Capabilities

### New Capabilities

- `ticketing`: Staff-managed ticket type catalogue, passenger consultation, immutable terms, and the security, persistence and verification requirements attached to that behaviour.

### Modified Capabilities

None. Existing `platform-foundation` and `delivery-pipeline` behaviour remains applicable; implementation gaps in migrations and verification are addressed locally without changing their requirements.

## Impact

- **Owner:** ticketing. Planned files: `ticketing/app.py`, new `ticketing/handlers/ticket_types.py`, `ticketing/services/ticket_types.py`, `ticketing/repositories/ticket_types.py`, `ticketing/domain/ticket_types.py`, `ticketing/auth.py`, `ticketing/migrate.py` and package initializers. Reuse Flask, psycopg and `shared/platform_common/{db,runtime}.py`; introduce no shared domain model or new persistence technology.
- **Contract:** extend `contracts/openapi/ticketing-v1.yaml` additively, preserving `/health` and `/version`. Web is the HTTP consumer and its owner reviews the interface; no web implementation is planned. Core owner supplies the JWT agreement; Core endpoints/accounts are not implemented here. Notification is unaffected. No event contract, publisher, consumer, broker or trip-backfill change is required.
- **Database:** add `ticketing/migrations/002_ticket_types.sql` (identity, immutable revisions and creation-retry records); a runner records applied versions/checksums without changing `001_foundation.sql` or other services' databases.
- **Tests:** add service unit tests, PostgreSQL repository/migration/restart/concurrency integration tests, OpenAPI request/response/security contract tests, and HTTP acceptance tests against a deployed ticketing container. Existing tests provide foundation checks only and do not prove this feature.
- **Dependencies:** Core-owned JWT profile and owner-approved project ADR; Web/Ticketing contract review; Docker/PostgreSQL test environment; explicit execution of integration/acceptance suites. Current CI installs Core dependencies only and has no live-database feature-test stage; record this external integration dependency without editing `.github/workflows/ci-cd.yml`.
- **Documents/configuration:** update `README.md`, add `docs/ticket-types.md`, and record the agreed JWT profile in the next available `docs/adr/NNN-*.md` during implementation. Plan service-local migration startup in `ticketing/Dockerfile`; only after agreement, list and wire actual required auth configuration in `.env.example` and ticketing's `docker-compose.yml` environment. No secret values are proposed. Test-only Compose configuration may be added separately from the shared pipeline.
- **Planning deliverables:** this proposal, `specs/ticketing/spec.md`, `design.md`, `tasks.md`, and CLI-generated `.openspec.yaml`; implementation evidence in `review.md` is a future final task.
