## ADDED Requirements

### Requirement: Staff consult past activity over a date range in the web application

The web application SHALL let staff choose a period of Lisbon dates of at most 31 days and an optional line, and SHALL show for that period the trips by status from core, the disruptions whose window overlaps it from core, and the accepted and rejected validation totals from Ticketing. Each section SHALL load and fail on its own.
Implements: FR-HIS-02, FR-ACC-04, NFR-SEC-01, NFR-AVL-03, NFR-COM-05, NFR-DAT-03

#### Scenario: Staff consult a week of activity

- **WHEN** staff choose a line and the period `2026-12-01` to `2026-12-07`
- **THEN** core receives the trip read for those service days and the disruption read for the period's bounds in UTC, Ticketing receives the validation read for the same bounds, and the screen shows the trip counts by status, the disruptions and the validation totals

#### Scenario: The period includes a clock change

- **WHEN** staff choose the period `2026-10-25` to `2026-10-25`, the day Lisbon moves from UTC+1 to UTC+0
- **THEN** the disruption and validation reads use the bounds `2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z`, a day of 25 hours, and the trip read uses the service day `2026-10-25`

#### Scenario: Ticketing is down

- **WHEN** the validation read answers `503` twice
- **THEN** the validation section shows that the data could not be loaded, with a retry, and the trip and disruption sections stay shown

#### Scenario: The period breaks a rule

- **WHEN** the last day is before the first, or the period spans more than 31 days
- **THEN** the screen names the problem and sends nothing

#### Scenario: More trips than the screen reads

- **WHEN** core still has a `next_cursor` after five pages of trips
- **THEN** the screen says the counts cover the first 2500 trips

#### Scenario: A visitor opens past activity

- **WHEN** a visitor who is not signed in opens `/staff/activity`
- **THEN** the screen shows that a staff account is required, and no request is sent
