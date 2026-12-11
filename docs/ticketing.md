# Ticketing data and interfaces

The [Ticketing v1 contract](../contracts/openapi/ticketing-v1.yaml) describes the catalogue, purchases, passenger and staff ticket reads, boarding validation, staff validation history ([ADR-012](adr/012-staff-validation-history.md)) and occupancy.

## Ticket type catalogue

Ticketing validates `JWT_PUBLIC_KEY` at startup and verifies Core's access tokens locally through the shared verifier from ADR-005. Protected endpoints require the role declared in the OpenAPI contract. Purchases continue to scope the idempotency key to the passenger account UUID in the verified token.

Anyone can list active types at `GET /api/v1/ticket-types` or read one by appending its UUID. An empty catalogue returns 200 with an empty list. Inactive and unknown types return 404 on detail.

Staff use a Core bearer token with `GET /api/v1/admin/ticket-types` to list active and inactive types in UUID order. Send `active=true` or `active=false` to filter by status. Each type includes its latest published revision. When a type has no published revision, the response contains its UUID, active flag and `revision: null`.

Staff use a Core bearer token to create types with `POST /api/v1/admin/ticket-types`. Web must send a fresh `Idempotency-Key` per creation intent and reuse it for retries. An identical retry by the same staff account returns the original 201 representation, including after a subsequent revision. Reusing the key for different input returns 409. Migration 004 stores the request and original response in Ticketing for the lifetime of the type. The earlier application can run against the additive schema.

Use `PUT /api/v1/admin/ticket-types/{ticket_type_id}` to replace the full configuration. Set `active` to false to deactivate. Changes to commercial terms append a revision and preserve earlier purchases. For an existing type with no revision, the first replacement publishes revision 1.

Names and conditions must contain non-whitespace text and exclude NUL characters. Price is whole cents from 0 to 2147483647 with a three-letter uppercase currency. Validity in minutes and permitted journeys range from 1 to 2147483647. Invalid input returns 400. Catalogue writes retain the two-second connection timeout and 200 ms statement timeout. A database failure returns 503 and an interrupted write rolls back.

Catalogue reads allow up to 50 ms to obtain a pooled connection and 150 ms for the SQL statement, including lock waits. The pool opens PostgreSQL connections in the background with libpq's two-second connection timeout. Reads return 503 `DEPENDENCY_UNAVAILABLE` when the configured database cannot supply a connection or answer within those budgets. A missing `TICKETING_DATABASE_URL` returns 500 `CONFIGURATION_ERROR` on catalogue reads and writes.

## Ticket purchases

A passenger sends `POST /api/v1/purchases` with a Core bearer token, an `Idempotency-Key` for this intent and a JSON object containing only `ticket_type_id`. Ticketing takes the account from the token and the price, currency, validity and journey count from the current available revision. Approval returns HTTP 201 with `purchase_id` and `ticket_id`. The ticket is issued with validity starting at the purchase instant in UTC.

Ticketing simulates payment locally as specified in ADR-009. Set `TICKETING_PAYMENT_MODE=approve` (default) or `decline` in the Compose environment and recreate the Ticketing service to change the demo mode. A decline returns 422 `PAYMENT_DECLINED` and records a failed purchase. Web can offer a new attempt with a fresh key after the passenger explicitly chooses to buy again.

Web must use a 4 s per-attempt timeout for purchases and must not retry automatically. After a timeout, lost response or 503, the passenger can retry manually with the same type, account and key. This replays a committed approval or decline even after a restart or price change. Another type under that key returns 409. Unknown types return 404 and unavailable types return 422 `TICKET_TYPE_UNAVAILABLE`. Purchase statements have a 200 ms timeout, including lock waits, and the connection timeout is two seconds. A failed transaction leaves no partial issuance. On application rollback, retain the purchases and tickets in the existing migration 003 tables.

A retry with the same account, key and type returns 503 `PURCHASE_RECONCILIATION_REQUIRED` if a stored purchase is still `pending` or `completed` without a ticket and has no cancellation. Web explains that manual review is needed and keeps the original key. A temporary database error still returns 503 `DEPENDENCY_UNAVAILABLE` and also keeps the key. After a recorded cancellation, a retry returns 422 `PURCHASE_CANCELLED` and Web allows an explicit new purchase with a fresh key. Neither replay runs payment or issues a ticket.

### Reconcile an incomplete purchase

An authorised Ticketing deployment operator verifies the passenger account through the support request, then lists incomplete purchases for that account from the deployment directory. The output shows the purchase ID, ticket type ID, state and UTC purchase time. It omits idempotency keys and credentials.

```sh
docker compose run --rm ticketing-migrate python -m ticketing.reconcile_purchase list <account-id>
```

Match the incomplete row to the reported purchase. Confirm no payment was taken before cancelling. Under ADR-009, v1 payments are simulated locally and have no external payment effect. If the purchase cannot be identified or the payment outcome is uncertain, leave it unresolved. The command separately checks the account, purchase state and absence of a ticket. Use a support reference with no personal data.

```sh
docker compose run --rm ticketing-migrate python -m ticketing.reconcile_purchase cancel \
  <account-id> <purchase-id> --reference <support-reference> --confirm-no-charge
```

After the command confirms the cancellation, ask the passenger to retry the original purchase to receive its definitive result. The command keeps the original purchase and key and records only one cancellation. If a repeat reports that no cancellation was recorded, check the listing and the original outcome before any further action. A failed operation can be safely repeated with the same inputs.

Migration 007 adds the cancellation table. Keep it when rolling back the application to preserve the recorded outcomes. The previous application can run against the same schema and falls back to its generic 503 for incomplete purchases until the newer version is restored.

## Passenger tickets

Use a passenger bearer token to call `GET /api/v1/tickets` or `GET /api/v1/tickets/{ticket_id}`. The list includes expired and exhausted tickets and returns an empty array when the account holds none. Both endpoints expose the purchased type and revision, remaining journeys, and the original UTC validity window. Detail returns the same 404 for an unknown ticket or one held by another passenger.

A ticket is usable from `valid_from` through the instant before `valid_until` while it is issued and has journeys remaining. A ticket without journeys is exhausted. An issued ticket with journeys becomes expired at `valid_until`. Ticket reads derive the effective state without modifying stored history.

Ticketing returns 503 when its database is unavailable or the read times out. Web uses the consultation profile of 200 ms per attempt and one retry after 50 ms for retryable failures.

## Staff ticket consultation

Staff use a Core bearer token with `GET /api/v1/admin/tickets` to search across passenger accounts. Filter by `account_id`, `ticket_type_id`, effective `state`, or a purchase period. The `from` bound is inclusive and `until` is exclusive, compared as UTC instants. Results are ordered by purchase time descending, then ticket UUID descending. The default page size is 50 and the maximum is 100. Pass `next_cursor` with the same filters and limit to continue.

Staff can use `GET /api/v1/admin/tickets/{ticket_id}` to read the owner UUID, purchased type and revision, purchase time, effective state, validity and journeys remaining. These operations only read data. Passenger endpoints still scope records to the caller's account.

## Trip occupancy

`GET /api/v1/trips/{trip_id}/occupancy` returns the estimate, planned capacity and available capacity. A known trip starts with zero projected boardings. Ticketing reuses a stored trip snapshot and backfills a missing one from Core. An unknown trip returns 404. Unavailable storage or exhausted backfill returns 503. A cold read can exceed the Web consultation timeout while Ticketing fills its local cache.

Staff can call `GET /api/v1/admin/trips/{trip_id}/occupancy` with optional UTC `from` (inclusive) and `until` (exclusive) bounds. The endpoint returns observations in chronological order with the capacity recorded at the time, or an empty list for a known trip without matching observations.

The Ticketing trip-event worker consumes Core's snapshots from `ticketing.core-events.v1`. Compose sets its `RABBITMQ_URL` for the `ticketing` broker user, which may only read that queue, from `RABBITMQ_TICKETING_PASSWORD` (ADR-016). The worker starts alongside the HTTP service and occupancy projector. It acknowledges a delivery after committing both the inbox marker and the snapshot update, and retries transient failures without blocking HTTP reads. Duplicate and older snapshots cannot replace the current trip version. If the broker is temporarily unavailable, already cached trips remain readable.

The Ticketing process polls for committed accepted validations and records one observation per validation. Rejected validations do not contribute. The published estimate is bounded by the current capacity, and recorded observations retain their original capacity. For scheduled trips, all remaining passengers are estimated to leave at the last served stop's expected UTC arrival. This includes diversion alternatives and skips stops with no replacement. The current estimate becomes zero at that instant. The worker appends one final zero observation and keeps earlier entries. If a projection fails, the worker logs the failure, continues processing other trips and retries the failed work after reaching the end of the pending list.

Migration `006_terminal_alighting` maintains the cutoff from cached snapshots and enforces a single terminal observation per trip. To roll back, redeploy the previous Ticketing image and retain the additive migration, validations, observations and trip snapshots. Broker deliveries remain queued while the previous image runs.

## Core boundary

Core owns accounts, trips, stops, lines and scheduled capacity. Ticketing consumes the full trip snapshot on the `ticketing.core-events.v1` queue. Every `core.trip.*` event uses the versioned envelope and includes the trip ID, line, status, capacity and ordered stops. The [trip schema](../contracts/schemas/trip-v1.schema.json) is also the response to Core's `GET /api/v1/trips/{trip_id}`, which Ticketing calls when a requested trip is missing from the local read model.

Keep one local snapshot per trip. Record the event ID and apply a newer snapshot atomically. Duplicate events and older snapshots leave the current copy intact. During an outage, use the local copy. For a required validation backfill, allow three 250 ms attempts separated by 50 and 100 ms. Exhaustion returns 503 before consuming a journey. A definitive unknown trip returns 404. Core access is limited to these APIs and events. Ticketing owns all commercial and boarding records.

## Integration and reliability checks

Run `make test-integration` with Docker to provision PostgreSQL and RabbitMQ and load the broker definitions. The GitHub Actions backend job provisions the same services, runs Ruff and runs the full pytest suite. To run a narrower selection against an isolated test stack, set `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL` and run the test modules below with `python -m pytest`.

| What the checks verify | Automated evidence |
| --- | --- |
| Schema upgrades, historical data and Ticketing database constraints | `ticketing/tests/test_ticketing_schema.py`, `ticketing/tests/test_validations.py`, `ticketing/tests/test_terminal_alighting.py` |
| Versioned HTTP contracts, backfill from Core's real HTTP endpoint and recovery after Core's database times out | `ticketing/tests/test_ticketing_contract.py` and `ticketing/tests/integration/test_core_trip_contract.py` |
| Ticketing's HTTP response timeout and bounded retries when Core accepts a connection but never replies | `ticketing/tests/test_backfill.py::test_nfr_com_05_backfill_times_out_and_retries` |
| Routing through RabbitMQ, redelivery after a lost consumer connection, transactional rollback, deduplication and older snapshots | `ticketing/tests/test_trip_events.py` and `ticketing/tests/test_trip_event_worker.py` |
| Purchase and validation retries, and one occupancy observation per committed boarding | `ticketing/tests/test_purchases.py`, `ticketing/tests/test_validations.py`, `ticketing/tests/test_occupancy.py` |

The Core recovery test locks the trip table until Ticketing returns 503, verifies that no snapshot was cached, releases the lock and retries. The next request fills the cache, and that copy stays readable during a subsequent outage. The broker recovery test closes a consumer connection after the inbox and snapshot commit, before acknowledging the delivery. RabbitMQ redelivers the same message to a fresh consumer, which acknowledges it while leaving one inbox row and retaining the cached snapshot.

The redelivery test covers the consumer side of NFR-REL-02. RabbitMQ keeps the Core event eligible for redelivery after the Ticketing transaction commits and until Ticketing acknowledges it. Ticketing applies it only once (NFR-COM-06). The #39 validation commands and results are recorded in [PR #163](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/163) and its [CI checks](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/163/checks).

## PostgreSQL model

| Table | Relationships and lifetime |
| --- | --- |
| ticket_types | Stable UUID, availability flag. Deactivate types to retire them. |
| ticket_type_revisions | Append one numbered revision per change of commercial terms. Retain historic prices, conditions and journey allowances. |
| purchases | References the purchased revision, records agreed price, outcome and Core account UUID. A passenger's request key identifies one purchase across retries. |
| tickets | Each purchase can issue one ticket. Its owner must match the purchase. Preserve the validity window and remaining journeys after expiry. |
| validations | Append one decision with ticket, owner, trip, line, stop and UTC instant. A passenger's validation key is unique. Persist the line at boarding for historic queries. |
| trip_occupancy_observations | Per-trip ordered snapshots retain capacity at observation time. For a boarding, reference the accepted validation once. Other observations can capture alighting. Available capacity equals capacity minus occupancy. |

Core account and stop identifiers are opaque UUIDs. Trip references point to Ticketing's local trip read model. Purchase and issuance use a transaction. Validation consumes a journey in the same transaction as the decision. Occupancy writers lock the trip before appending the next observation version. Before terminal arrival, current occupancy counts projected boardings up to the latest known capacity. Historical reads use the stored observations, including the final zero. Retain operational history across restarts and type changes. The model stores no passenger contact details.

The existing `ticketing-migrate` service applies the versioned migrations through yoyo with the migration role. The application role can read and insert history but cannot update or delete revisions, validations or occupancy observations. The additive upgrade preserves the previous application's tables. For a release rollback, restore the previous image and retain the data. Use the SQL rollback on disposable databases or after an explicitly authorized data recovery procedure.

### Retention in v1 (proposed for review)

Under NFR-DAT-01 and FR-HIS-01, v1 retains ticket types and all revisions for the life of the system, including after deactivation. Purchases and issued tickets remain for the same period after purchase failure, expiry or exhaustion so historical issuance and retries remain traceable. Validation decisions and occupancy observations remain append-only for that period to support trip history. V1 has no scheduled purge for these six tables.

`trip_read_model` retains the latest snapshot per trip indefinitely, including after arrival, cancellation or withdrawal, so historical occupancy remains readable. A newer Core snapshot replaces the cached row. `processed_events` retains consumed Core event IDs indefinitely to deduplicate late redeliveries. Neither table has a scheduled purge in v1.
