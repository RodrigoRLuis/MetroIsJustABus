# Reconciliation design

## Context

The simulated purchase flow commits completion and issuance together or records a decline. It never writes a pending purchase. The legacy schema allows exceptional incomplete rows. The Ticketing and Web owners agreed on manual cancellation as relayed by Simão on 2026-12-10.

## Goals / Non-Goals

Provide a safe operator action and a definitive outcome on the original Web intent. The scope is the v1 simulator in ADR-009. Automatic repair, financial refunds and staff HTTP access are outside the change.

## Decisions

### TD-001 — Record an operator decision without replacing the purchase

FR-TKT-05, NFR-COM-06, NFR-REL-01. Use the existing Ticketing migration container credentials to run a Ticketing command over its own database. Operators can list incomplete purchases by verified account ID, then cancel by account ID and purchase ID with a support reference and confirmation that no payment was taken. The simulator makes no external payment. An uncertain record stays unresolved. The reconciliation service locks the purchase row, checks for a ticket and eligible status, and asks the repository to insert one cancellation in the same transaction. The original intent stays reserved. The service rejects failed purchases and any purchase with a ticket. Deleting the purchase would reopen the same idempotency key.

This procedure uses the deployment operator's existing database maintenance access. Each action is scoped to an explicitly verified account. The application database role has read-only access to cancellation records. Passenger and staff HTTP access remains scoped by Invariant 1. Authorised operators run the CLI with the existing migration credentials. A staff HTTP endpoint would expand cross-account permissions at the application boundary.

### TD-002 — Replay the decision on the existing purchase endpoint

FR-TKT-05, NFR-COM-06, NFR-REL-01. Web calls Ticketing synchronously through `contracts/openapi/ticketing-v1.yaml` with the existing 4 s timeout and manual same-key retry. Keep temporary dependency failures at 503 `DEPENDENCY_UNAVAILABLE`. An incomplete row returns 503 `PURCHASE_RECONCILIATION_REQUIRED`; a recorded cancellation returns 422 `PURCHASE_CANCELLED`. Existing Web versions already preserve 503 intents and treat 422 as definitive. Updated Web gives distinct feedback and keeps the original key until the definitive cancellation. An extra status endpoint or polling would duplicate the purchase replay mechanism. This adds no cross-component transaction: the durable local cancellation determines the response on the next retry.

Using 503 for this unresolved state is a deliberate exception to the convention that reserves 503 for dependency outages. Both 409 and 422 would cause existing Web versions to clear the original key as a definitive result, so the passenger could start a second purchase before the operator confirms the outcome of the first. The distinct 503 error code lets current Web explain the need for reconciliation while preserving safe retries during independent deployment.

## Risks / Trade-offs

- An operator must verify the account and confirm that no payment was taken. If the evidence is uncertain, the existing intent stays blocked. Never rerun payment or manually delete an intent.
- An interrupted operator command can be repeated safely. A bounded database transaction and a unique cancellation per purchase prevent conflicting outcomes.

## Migration Plan

Apply additive Ticketing migration 007 before starting the new service. Cancellation records follow the lifetime of their purchase records. Reverting the application keeps the migration and records in place. The previous application can read original purchases and returns its legacy 503 for reconciled incomplete rows until the new version is restored. The schema rollback takes an exclusive table lock and refuses to drop the table once a cancellation has been recorded.
