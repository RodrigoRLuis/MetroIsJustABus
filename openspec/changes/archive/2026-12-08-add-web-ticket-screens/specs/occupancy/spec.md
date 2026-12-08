## ADDED Requirements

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
