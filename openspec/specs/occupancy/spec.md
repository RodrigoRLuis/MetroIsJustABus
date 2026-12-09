# occupancy Specification

## Purpose

Provide a bounded estimate of trip occupancy and retain its observations for operational history.

## Requirements

### Requirement: Current trip occupancy and available capacity

Ticketing SHALL expose the current occupancy estimate, observation instant, planned capacity and available capacity for a known trip through Ticketing v1.
Implements: FR-OCC-01, FR-OCC-03, FR-OCC-05, NFR-COM-05

#### Scenario: Upcoming trip with no boardings
- **WHEN** a caller requests a known upcoming trip with no projected boardings
- **THEN** the API returns 200 with zero occupancy and available capacity equal to the trip capacity.

#### Scenario: Trip with projected boardings
- **WHEN** a caller requests a known trip with an occupancy estimate
- **THEN** the API returns 200 with occupancy between zero and capacity and available capacity equal to their difference.

#### Scenario: Unknown trip
- **WHEN** a trip snapshot is absent locally and Core confirms the trip does not exist
- **THEN** the API returns 404 NOT_FOUND.

#### Scenario: Backfill or storage fails
- **WHEN** no local snapshot is available and Core cannot supply one within the backfill budget, or Ticketing storage fails
- **THEN** the API returns 503 DEPENDENCY_UNAVAILABLE.

#### Scenario: Cached trip during a Core outage
- **WHEN** the local snapshot remains available during a Core outage
- **THEN** the API serves the local estimate without contacting Core.

### Requirement: Staff can consult occupancy history

Ticketing SHALL retain append-only occupancy observations for the life of the system and return them in time order to authenticated staff, optionally filtered by an inclusive start and exclusive end in UTC.
Implements: FR-OCC-04, NFR-SEC-01, NFR-COM-05, NFR-DAT-01

#### Scenario: Historical observations
- **WHEN** staff request occupancy history
- **THEN** the API returns the matching observations with the capacity recorded at each observation, or an empty list for a known trip with no matching records.

#### Scenario: Invalid history bounds
- **WHEN** the requested interval is invalid
- **THEN** the API returns 400 INVALID_INPUT.

#### Scenario: Unauthorized requester
- **WHEN** the request has a missing or invalid token, or is authenticated as a passenger
- **THEN** the API returns 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.

#### Scenario: History read fails
- **WHEN** Ticketing storage is unavailable or the history query times out
- **THEN** the API returns 503 DEPENDENCY_UNAVAILABLE without a partial result.

### Requirement: Accepted boardings update occupancy once

Ticketing SHALL apply committed accepted validations to occupancy asynchronously and record each contribution at most once. Occupancy SHALL remain within the current trip capacity.
Implements: FR-OCC-02, FR-OCC-03, FR-OCC-06, NFR-COM-02

#### Scenario: Boarding accepted or rejected
- **WHEN** Ticketing processes a committed accepted validation
- **THEN** it appends at most one observation linked to that validation and the public estimate reflects the boarding within the capacity bounds.
- **WHEN** a validation is rejected
- **THEN** it contributes nothing.

#### Scenario: Duplicate, concurrent or interrupted projection
- **WHEN** projection retries after a restart or concurrent workers encounter the same accepted validation
- **THEN** at most one linked observation commits and unprocessed validations remain eligible for a later attempt.

#### Scenario: One trip cannot be projected
- **WHEN** an accepted validation cannot be projected for one trip
- **THEN** its failed attempt leaves no observation, remains eligible for retry and does not prevent other trips from progressing.

#### Scenario: Capacity changes
- **WHEN** the local read model contains a newer Core snapshot with a different planned capacity
- **THEN** the current estimate uses the new bounds and existing observations retain the capacity at which they were recorded.

### Requirement: Passenger occupancy indication on upcoming and ongoing trips

The web application SHALL show, on the screen of a scheduled trip whose last stop's expected time has not passed, an occupancy level in words ("Seats available", "Busy" from 70% occupied, "Full") with the observation time, and its date when it is from another Lisbon day, from Ticketing's public occupancy read.
Implements: FR-OCC-05, NFR-AVL-03, NFR-COM-05

#### Scenario: Upcoming or running trip

- **WHEN** a passenger opens a scheduled trip whose last stop's expected time is later than now
- **THEN** the client calls `GET /api/v1/trips/{trip_id}/occupancy` without a token and shows the level and the Lisbon time of the observation

#### Scenario: Finished, cancelled or withdrawn trip

- **WHEN** the trip's last stop's expected time has passed, or the trip is cancelled or withdrawn
- **THEN** the client does not read occupancy and no indication is shown

#### Scenario: Observation from another day

- **WHEN** the trip has no boardings yet and `observed_at` is the trip's capture time on an earlier Lisbon day
- **THEN** the indication shows the observation's date and time, so an old estimate does not read as current

#### Scenario: Trip unknown to Ticketing

- **WHEN** Ticketing answers `404`
- **THEN** the screen says no occupancy information is available for the trip

#### Scenario: Ticketing unavailable

- **WHEN** the occupancy read fails after its retry with `503`, a timeout or a gateway error, including a first read that waits for Ticketing to fetch the trip from Core
- **THEN** the trip's times stay shown with a notice and a retry action for the occupancy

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

### Requirement: Staff consult trip occupancy in the web application

The web application SHALL let staff choose a line, a service day and a trip, and SHALL show the trip's current occupancy and available capacity and its recorded observations in time order, with each observation's time in Lisbon.
Implements: FR-OCC-04, FR-ACC-04, NFR-SEC-01, NFR-DAT-03, NFR-AVL-03

#### Scenario: Staff consult a trip's occupancy

- **WHEN** staff choose a trip
- **THEN** the screen shows its current occupancy and available capacity, and each recorded observation with its time, occupancy and capacity

#### Scenario: A trip without observations

- **WHEN** Ticketing answers the history of a known trip with an empty list
- **THEN** the screen says no observations are recorded for the trip

#### Scenario: Ticketing is down

- **WHEN** the occupancy reads answer `503` twice
- **THEN** the screen shows that the data could not be loaded, with a retry, and the trip list stays shown

#### Scenario: Ticketing rejects the role

- **WHEN** Ticketing answers the occupancy history with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required
