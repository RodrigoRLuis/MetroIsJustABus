# Occupancy delta

## ADDED Requirements

### Requirement: Core events refresh cached trip snapshots

Ticketing SHALL apply the newest valid trip snapshot from Core's trip events to its local read model, and SHALL use that snapshot's capacity for the current estimate while preserving existing occupancy observations.
Implements: FR-OCC-01, FR-OCC-03, FR-OCC-04, NFR-ARC-04, NFR-COM-02, NFR-COM-04, NFR-COM-05, NFR-COM-06, NFR-REL-06

#### Scenario: Capacity changes on a cached trip
- **WHEN** Core publishes a newer trip snapshot with changed capacity for a trip already cached by Ticketing
- **THEN** Ticketing's current occupancy response uses the new capacity and clamps the estimate to it without changing historical observations.

#### Scenario: Deliver a duplicate or older snapshot
- **WHEN** the broker delivers the same event again or an earlier snapshot arrives after a newer one
- **THEN** the current snapshot and its capacity stay unchanged and boarding contributions are unaffected.

#### Scenario: Database cannot commit the delivery
- **WHEN** storage fails while Ticketing updates a snapshot or records its event ID
- **THEN** the delivery remains eligible for retry, and neither a partial snapshot nor a processed marker is committed.

#### Scenario: Invalid event
- **WHEN** an event does not match an assigned trip contract
- **THEN** Ticketing rejects it through the existing dead-letter path and continues with subsequent valid deliveries.

#### Scenario: Broker unavailable
- **WHEN** the broker is temporarily unavailable and a trip is already cached
- **THEN** Ticketing continues serving that snapshot and resumes processing events when the broker is reachable.

### Requirement: Terminal arrival clears the occupancy estimate

Ticketing SHALL estimate that passengers leave at the last served stop's expected arrival on a scheduled trip. Ticketing SHALL report zero current occupancy from that instant and append one final zero-occupancy observation without changing earlier observations.
Implements: FR-OCC-03, FR-OCC-04, FR-OCC-07, NFR-DAT-01, NFR-DAT-03

#### Scenario: Last served stop after midnight or diversion
- **WHEN** a trip reaches its last served stop, including an alternative stop after a diversion, across midnight or a daylight-saving transition
- **THEN** Ticketing uses the UTC expected arrival instant as the cutoff. Skipped stops with no alternative do not extend the window.

#### Scenario: Terminal work is retried or concurrent
- **WHEN** workers encounter the same due trip repeatedly or concurrently
- **THEN** exactly one terminal observation is appended, earlier observations remain available, and late boarding projection does not reopen the estimate.

#### Scenario: Snapshot changes before the cutoff
- **WHEN** a newer snapshot updates the expected arrival before alighting is applied
- **THEN** Ticketing uses the updated cutoff. Cancelled or withdrawn snapshots do not produce a terminal observation.

#### Scenario: Projection is delayed
- **WHEN** a completed trip is read before the worker appends its terminal observation
- **THEN** the current estimate is zero and the worker can still append the final entry on a later pass.
