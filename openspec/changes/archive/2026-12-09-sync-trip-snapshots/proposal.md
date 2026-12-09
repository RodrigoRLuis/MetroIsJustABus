# Proposal

## Why

Ticketing can fetch a missing trip from Core and project real boardings, but an existing cached trip can keep stale capacity and disruption information because its event queue has no running consumer. Connect that queue to the Ticketing read model and apply the terminal alighting estimate to complete #38.

Requirements: FR-OCC-01 (Must), FR-OCC-03 (Must), FR-OCC-04 (Must), FR-OCC-07 (Should), NFR-ARC-04 (Must), NFR-COM-02 (Must), NFR-COM-04 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-REL-06 (Should).

## What Changes

- Start a Ticketing worker on the existing RabbitMQ queue for Core trip snapshots.
- Apply newer trip snapshots and record their event IDs transactionally. Keep the current capacity and trip state on duplicate or older deliveries.
- Verify that a real Core capacity update reaches a cached trip, that occupancy uses the new bounds and that historical observations retain their recorded capacity.
- At the expected arrival at the last served stop, set the occupancy estimate to zero and append one final zero observation while retaining earlier observations.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `occupancy` — refresh local capacity from Core events and apply the terminal alighting estimate.

## Impact

Ticketing owns its local trip read model, inbox and occupancy history. Core owns the existing `contracts/events/core.trip.*-v1.schema.json` and `contracts/schemas/trip-event-data-v1.schema.json` contracts. The worker uses the existing queue and bindings in `infra/rabbitmq/definitions.json` and needs the broker URL in `docker-compose.yml`. Migration `006_terminal_alighting` adds the stored cutoff and the unique terminal observation marker. Update `contracts/openapi/ticketing-v1.yaml` and `docs/ticketing.md`. Web still consumes the same occupancy response shapes.

Verification includes Ticketing unit tests, HTTP and event contract tests, and integration tests using PostgreSQL and RabbitMQ.
