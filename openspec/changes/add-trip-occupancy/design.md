# Design

## Context

Ticketing v1 already describes current trip occupancy and staff history. Migration 003 stores ordered observations and enforces a unique accepted validation reference for each boarding contribution. Core supplies planned capacity in the versioned trip snapshot. Ticketing contains a snapshot parser and a bounded Core trip backfill client. The API and projector need to wire these pieces to PostgreSQL and the running service.

## Goals / Non-Goals

- Deliver the read API first so Web #59 can integrate using stable examples.
- Verify projection with committed test rows until #37 provides the real accepted validation flow.
- Keep ticket acceptance, journey consumption and validation history in #37. Keep passenger display in #59.

## Decisions

### TD-001 Occupancy reads from the local trip model

FR-OCC-01, FR-OCC-03, FR-OCC-04, FR-OCC-05, NFR-COM-05, NFR-SEC-01. Use the existing synchronous REST endpoints in `contracts/openapi/ticketing-v1.yaml` because Web needs a snapshot on demand. Keep current occupancy public and protect history with local staff token verification. Keep the existing response fields. History orders observations by time and version, applies UTC bounds and retains the capacity from each record.

Use `trip_read_model` before calling Core. Reuse snapshot ingestion and version checks where wired, and persist the existing bounded trip backfill on a cache miss. Core owns the source data. The trip schema and Core OpenAPI remain the contract. Core events arrive asynchronously to keep known trips readable during outages. Older snapshots and duplicate deliveries leave the retained row intact. A successful backfill upserts only a newer snapshot. A definitive miss returns 404 and unavailable storage or exhausted backfill returns 503. Repeated GETs can safely reuse the same snapshot. No cross-component write transaction is needed.

Reuse the Core backfill profile of three attempts of 250 ms with 50 ms and 100 ms backoff and preserve the correlation ID. Bound each PostgreSQL statement to 200 ms and connection establishment to 2 s. Propose the Web consultation budget of 200 ms per attempt and one retry after 50 ms for warm reads. A cold read may exceed that client budget while backfill completes. In that case Web can show temporarily unavailable and retry on refresh. Confirm the contract and timeout with the Web owner before marking the first phase ready. Looking up Core on every read would make the API depend on Core even for cached trips.

### TD-002 Asynchronous projection of committed validations

FR-OCC-02, FR-OCC-03, FR-OCC-06, NFR-COM-02, NFR-DAT-01. Treat committed accepted validation rows as durable work in Ticketing PostgreSQL. A projection loop in the existing Ticketing deployment processes bounded batches of accepted validations without linked observations. It runs outside the HTTP request and resumes from stored observations after restart. A failed validation rolls back independently and leaves the remaining rows eligible. The worker advances past full batches of failed rows and returns to them on the next scan. It logs failures and waits one second between scans. Introducing a new RabbitMQ producer would conflict with the current architecture.

Serialize projection per trip inside a database transaction, recheck whether the validation has an observation, and append the next version. Rely on the unique validation reference and version constraints as the final guards. Use the count of distinct recorded boarding contributions when applying current capacity so records above a temporary capacity limit are retained and can contribute if capacity increases. Clamp the public estimate to capacity. Capacity is a bound on the estimate. Any boarding admission rule belongs to validation and must follow #37. Preserve older observations as append-only history. Test concurrent runs, repeated work, rollback, capacity changes and rejected validations. Confirm the committed-row handoff using #37's actual HTTP endpoint before closing #38.

Ticketing owns occupancy observations in the append-only table from migration 003. This phase requires no schema migration, so the previous application can run against the same schema during rollback. Observations and their accepted validation references are retained for the life of the system, with no scheduled purge.

### TD-003 Proposed alighting estimate at the terminal

FR-OCC-07, NFR-DAT-03. Core supplies expected stop times and no passenger alighting signal or completed trip state. Propose treating all remaining riders as alighted at the last served stop's expected UTC instant. A partial decrease at intermediate stops would be an unsupported estimate. Require team agreement before implementing this part. After the cutoff, return zero occupancy even if late projection catches up. Preserve boarding observations and record a single terminal reset in history. Identify the reset explicitly if the existing schema cannot distinguish it reliably. If needed, use an additive migration and test the previous application against it. Derive time behaviour from UTC instants with an injected clock.

## Risks / Trade-offs

During worker downtime the estimate can lag. Committed accepted validations remain in the database and projection can resume safely. Roll back by redeploying the previous Ticketing image and retaining observations and accepted validations. The reading phase can be reviewed and released on its own. It must state that live boarding updates depend on the #37 handoff.
