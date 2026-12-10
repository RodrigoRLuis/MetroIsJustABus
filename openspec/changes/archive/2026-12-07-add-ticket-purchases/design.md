## Context

Migration 003 supplies a unique purchase per account and key, a unique ticket per purchase, random UUID defaults and a composite foreign key enforcing ticket ownership. The catalogue locks ticket_types before changing terms or availability. The purchase contract accepts a ticket type UUID and returns purchase and ticket UUIDs.

## Decisions

### TD-001 — Run a deterministic payment simulation

FR-TKT-04, FR-TKT-05. Apply ADR-009 in a local service dependency that receives the server-selected amount and currency. Propose a Ticketing environment setting with approve as the default and decline for demonstration and acceptance tests. Reject invalid settings at startup. Inject the simulator in tests. It has no side effects outside the purchase transaction. Random failures would make demos unpredictable and a client-controlled outcome would change the public input contract.

### TD-002 — Serialize one purchase intent and lock the selected type

FR-TKT-03, FR-TKT-05, FR-TKT-08, NFR-REL-01. In one bounded PostgreSQL transaction acquire a transaction-scoped advisory lock derived consistently from the account and key, then look up the purchase. Compare the type via its immutable revision. Replay committed outcomes before checking current availability. The database unique constraint remains authoritative. For a fresh intent, take a shared row lock on the type before reading its latest revision in a subsequent statement at READ COMMITTED. This orders purchases against catalogue PUT. An application-only lock would fail across workers.

Persist a declined purchase as failed and commit before mapping its outcome to HTTP 422. On approval, store the completed purchase and issued ticket together. Use database-generated UUIDs, purchased revision terms and one injected UTC instant for issuance and expiry. Roll back on infrastructure failure. Keep historical rows according to docs/ticketing.md. Roll back the application by redeploying the previous image while retaining the data. Use the existing schema.

Follow-up #94 (FR-TKT-05): look up purchases by account and SHA-256 digest only. Preserve the existing stored digest format so previously issued purchases still replay and long keys fit the PostgreSQL index. Ticketing has stored digests since the first released purchase flow.

### TD-003 — Preserve the v1 Web boundary

FR-TKT-03, FR-TKT-04, NFR-SEC-01, NFR-REL-01. Web submits POST /api/v1/purchases synchronously to receive the outcome. Authenticate locally against the Core token contract. Reuse its signature and claims verification and enforce the passenger role. The HTTP handler validates input and maps outcomes, the service owns purchase decisions, and the repository owns SQL. Confirm the verified account from the token. Reject additional fields and never accept payment details. An external gateway would require another communication path and reconciliation.

Document PAYMENT_DECLINED beside the existing 422 example in contracts/openapi/ticketing-v1.yaml, scoped to purchases. Web uses a 4 s per-attempt timeout to allow for the 2 s database connection timeout and six statements at up to 200 ms each. After a timeout, lost response or 503, the passenger can retry manually with the same key. Set explicit database connection and statement deadlines, including lock waits. No automatic POST retry. There is no new event, inter-service call or distributed transaction.

## Verification

Use controlled time across midnight and a Lisbon daylight-saving transition. Test payment approval and decline with the real HTTP entry point, concurrent sessions and a migrated PostgreSQL database. Check stored rows and UUID generation as well as status codes. Coordinate with #83 if its shared token helper is available when implementation starts.
