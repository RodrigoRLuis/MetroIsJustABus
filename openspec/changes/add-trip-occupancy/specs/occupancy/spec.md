## Purpose

Provide a bounded estimate of trip occupancy and retain its observations for operational history.

## ADDED Requirements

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
- **WHEN** a newer Core snapshot changes planned capacity
- **THEN** the current estimate uses the new bounds and existing observations retain the capacity at which they were recorded.

### Requirement: End-of-trip alighting estimate

Ticketing SHALL clear the current occupancy estimate at the end of the trip under the agreed alighting rule and preserve prior observations.
Implements: FR-OCC-07, NFR-DAT-03

#### Scenario: Terminal cutoff
- **WHEN** the trip reaches its agreed terminal cutoff
- **THEN** the current estimate falls to zero and historical boardings remain queryable. Delayed processing does not make the completed trip appear occupied.

#### Scenario: Overnight trip or clock change
- **WHEN** the trip crosses local midnight or a daylight-saving transition
- **THEN** Ticketing applies the cutoff at its UTC instant.
