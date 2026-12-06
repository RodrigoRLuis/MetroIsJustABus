# Ticketing data and interfaces

Web uses the planned operations in [Ticketing v1](../contracts/openapi/ticketing-v1.yaml). The operational health and version endpoints already exist. Issues #34–#38 implement the domain operations. Passenger identity comes from the locally verified Core JWT subject. Staff history exposes operational records through the staff interface.

## Core boundary

Core owns accounts, trips, stops, lines and scheduled capacity. Ticketing consumes the full trip snapshot on the `ticketing.core-events.v1` queue. Every `core.trip.*` event uses the versioned envelope and includes the trip ID, line, status, capacity and ordered stops. The [trip schema](../contracts/schemas/trip-v1.schema.json) is also the response to Core's `GET /api/v1/trips/{trip_id}`. On empty startup or a gap, page through `GET /api/v1/trips` using its cursor and update filter. On an unknown trip, request its individual snapshot.

Keep one local snapshot per trip. Record the event ID and apply a newer snapshot atomically. Duplicate events and older snapshots leave the current copy intact. During an outage, use the local copy. For a required validation backfill, allow three 250 ms attempts separated by 50 and 100 ms. Exhaustion returns 503 before consuming a journey. A definitive unknown trip returns 404. Core access is limited to these APIs and events. Ticketing owns all commercial and boarding records.

## PostgreSQL model

| Table | Relationships and lifetime |
| --- | --- |
| ticket_types | Stable UUID, availability flag. Deactivate types to retire them. |
| ticket_type_revisions | Append one numbered revision per change of commercial terms. Retain historic prices, conditions and journey allowances. |
| purchases | References the purchased revision, records agreed price, outcome and Core account UUID. A passenger's request key identifies one purchase across retries. |
| tickets | Each purchase can issue one ticket. Its owner must match the purchase. Preserve the validity window and remaining journeys after expiry. |
| validations | Append one decision with ticket, owner, trip, line, stop and UTC instant. A passenger's validation key is unique. Persist the line at boarding for historic queries. |
| trip_occupancy_observations | Per-trip ordered snapshots retain capacity at observation time. For a boarding, reference the accepted validation once. Other observations can capture alighting. Available capacity equals capacity minus occupancy. |

Core account and stop identifiers are opaque UUIDs. Trip references point to Ticketing's local trip_read_model. Purchase and issuance use a transaction. Validation consumes a journey using a guarded update in the same transaction as the decision. Occupancy writers append the next version and retry on a competing (trip_id, version) insert. Read the highest version for current occupancy. Retain operational history across restarts and type changes. The model stores no passenger contact details.

The existing ticketing-migrate service applies 003 through yoyo with the migration role. The application role can read and insert history but cannot update or delete revisions, validations or occupancy observations. The additive upgrade preserves the previous application's tables. For a release rollback, restore the previous image and retain the data. Use the SQL rollback on disposable databases or after an explicitly authorized data recovery procedure.

### Retention in v1 (proposed for review)

Under NFR-DAT-01 and FR-HIS-01, v1 retains ticket types and all revisions for the life of the system, including after deactivation. Purchases and issued tickets remain for the same period after purchase failure, expiry or exhaustion so historical issuance and retries remain traceable. Validation decisions and occupancy observations remain append-only for that period to support trip history. V1 has no scheduled purge for these six tables.
