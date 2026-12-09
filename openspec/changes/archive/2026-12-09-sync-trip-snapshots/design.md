# Design

## Context

Core now publishes trip events through its outbox (#127). RabbitMQ already binds the trip events to `ticketing.core-events.v1`. Ticketing has an event validation stub, a trip snapshot parser, a monotonic REST backfill upsert and the `processed_events` and `trip_read_model` tables. The accepted-boarding integration test shipped with #37.

## Goals / Non-Goals

Keep cached trip snapshots current through the existing queue. Estimate terminal alighting and preserve historical observations. Preserve the existing unknown-trip REST fallback. Bulk reconciliation after a delivery gap and per-passenger or intermediate-stop alighting are outside this phase.

## Decisions

### TD-001 Apply versioned snapshots atomically

FR-OCC-01, FR-OCC-03, FR-OCC-04, NFR-ARC-04, NFR-COM-02, NFR-COM-04, NFR-COM-06, NFR-REL-06. Core publishes full snapshots asynchronously under `contracts/events/core.trip.*-v1.schema.json` and `contracts/schemas/trip-event-data-v1.schema.json`. This keeps Core independent of Ticketing availability. Validate the event version and consumer assignment with the shared validator. Use the existing snapshot parser and the snapshot's `updated_at` as the version, consistent with REST backfill.

Insert the event ID into `processed_events` with conflict handling and upsert the snapshot only when its version is newer. Both writes use one Ticketing transaction. The conflict on event ID serializes a duplicate delivery, and the monotonic upsert resolves concurrent distinct deliveries and backfills. Acknowledge only after commit, even for an older event recorded as processed. Using receipt time would let a late delivery overwrite newer state. A separate commit for the inbox could make a failed snapshot look processed. Existing occupancy reads apply the stored capacity, while accepted validation contributions and historical observations remain intact.

### TD-002 Keep consumer failures isolated

NFR-ARC-04, NFR-COM-02, NFR-COM-04, NFR-COM-05, NFR-COM-06. Run a stoppable consumer alongside the occupancy projector in the Ticketing container. Pass the existing broker URL in Compose and use the queue declared by the existing topology. Reuse shared logging, schema validation and retry patterns without importing Notification's worker. A synchronous Core fetch on every occupancy read would make known trips depend on Core availability. A separate application component would duplicate deployment configuration.

Use the existing consumer retry profile as the asynchronous baseline, with a 2 s connection and database statement timeout and retries after 1, 2, 4 and 8 seconds for transient errors. Reject malformed or unsupported deliveries through the existing dead-letter route. If storage remains unavailable after retries, release the unacknowledged delivery and reconnect after backoff. Stop the worker cleanly with Ticketing. Broker failure must leave HTTP reads and the occupancy projector available. Preserve correlation IDs without logging event bodies or connection URLs. The existing bounded synchronous Core lookup still handles an unknown trip and keeps its current timeout, retries and 404/503 behavior.

### TD-003 Estimate terminal alighting once

FR-OCC-03, FR-OCC-04, FR-OCC-07, NFR-DAT-01, NFR-DAT-03. Simão confirmed the team's agreement that all remaining passengers are estimated to leave at the last served stop's expected arrival. Use the same served sequence as boarding. Skip stops marked not served when they have no alternative, and use the scheduled position's expected instant for a diversion alternative. Use the latest scheduled snapshot and compare UTC instants, including across midnight and daylight-saving transitions. A cancelled or withdrawn trip has no estimated terminal arrival. Per-passenger alighting would require unavailable data.

Store the cutoff in the trip read model and maintain it when a snapshot is inserted or replaced. Migration `006_terminal_alighting` fills it for existing snapshots and adds a unique marker for one terminal observation per trip. At the cutoff, the current read reports zero even if the worker has not run. The worker scans due trips in bounded batches, locks each trip, rechecks the cutoff and appends the zero observation with the planned capacity. The unique constraint and the shared trip lock protect against duplicate observations and competing boarding writes. A finalized estimate stays zero if a delayed snapshot arrives afterwards. Existing observations are retained. The final observation uses the cutoff, or the latest recorded instant if older data was projected after the cutoff. Late boarding contributions are recorded before the final observation in history. Deriving zero only at read time would leave staff without an auditable final observation.

Migration `006_terminal_alighting` uses a trigger so the cutoff stays correct when the previous image writes a snapshot during an application rollback. Calculating the cutoff in Python alone would reuse the boarding rule directly, but the previous image does not write that column. Its REST backfills could leave a missing or stale cutoff when the new image resumes. Keeping the trigger requires checking that the served-stop rule agrees with boarding whenever the trip snapshot contract changes. The worker appends one final observation for every eligible cached trip, including past trips with zero boardings. The migration backfills only the cutoff and preserves existing observations.

## Risks / Trade-offs

- Delayed broker delivery leaves the last known capacity and trip state visible until Ticketing catches up. The current snapshot is not replaced by a failed delivery.
- Rolling back to the previous Ticketing image pauses consumption. Restore the worker to resume from the durable queue, retaining the read model, inbox and occupancy history.
- The previous Ticketing image can run with the additive schema. Keep the migration and all historical observations during an application rollback.
