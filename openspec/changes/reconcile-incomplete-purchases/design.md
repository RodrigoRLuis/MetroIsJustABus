# Reconciliation design

## Context

The simulated purchase flow commits completion and issuance together or records a decline. It never writes a pending purchase. The legacy schema allows exceptional incomplete rows. The Ticketing and Web owners agreed on manual cancellation as relayed by Simão on 2026-12-10.

## Goals / Non-Goals

Provide a safe operator action and a definitive outcome on the original Web intent. The scope is the v1 simulator in ADR-009. Automatic repair, financial refunds and staff HTTP access are outside the change.

## Decisions

### TD-001 — Record an operator decision without replacing the purchase

FR-TKT-05, NFR-COM-06, NFR-REL-01. Use the existing Ticketing migration container credentials to run a Ticketing command over its own database. Operators can list incomplete purchases by verified account ID, then cancel by account ID and purchase ID with a support reference and confirmation that no payment was taken. The simulator makes no external payment. An uncertain record stays unresolved. The command locks the purchase row, checks for a ticket and eligible status, and inserts one cancellation in the same transaction. The original intent stays reserved. The command rejects failed purchases and any purchase with a ticket. The application database role can read but cannot write cancellation records. A staff HTTP endpoint would add a privileged cross-account operation. Deleting the purchase would reopen the same idempotency key.

### TD-002 — Replay the decision on the existing purchase endpoint

FR-TKT-05, NFR-COM-06, NFR-REL-01. Web calls Ticketing synchronously through `contracts/openapi/ticketing-v1.yaml` with the existing 4 s timeout and manual same-key retry. Keep temporary dependency failures at 503 `DEPENDENCY_UNAVAILABLE`. An incomplete row returns 503 `PURCHASE_RECONCILIATION_REQUIRED`; a recorded cancellation returns 422 `PURCHASE_CANCELLED`. Existing Web versions already preserve 503 intents and treat 422 as definitive. Updated Web gives distinct feedback and keeps the original key until the definitive cancellation. An extra status endpoint or polling would duplicate the purchase replay mechanism. This adds no cross-component transaction: the durable local cancellation determines the response on the next retry.

## Risks / Trade-offs

- An operator must verify the account and confirm that no payment was taken. If the evidence is uncertain, the existing intent stays blocked. Never rerun payment or manually delete an intent.
- An interrupted operator command can be repeated safely. A bounded database transaction and a unique cancellation per purchase prevent conflicting outcomes.

## Migration Plan

Apply additive Ticketing migration 007 before starting the new service. Cancellation records follow the lifetime of their purchase records. Reverting the application keeps the migration and records in place. The previous application can read original purchases and returns its legacy 503 for reconciled incomplete rows until the new version is restored. The schema rollback takes an exclusive table lock and refuses to drop the table once a cancellation has been recorded.
