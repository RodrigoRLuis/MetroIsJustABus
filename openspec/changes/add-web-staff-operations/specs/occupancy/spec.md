## ADDED Requirements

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
