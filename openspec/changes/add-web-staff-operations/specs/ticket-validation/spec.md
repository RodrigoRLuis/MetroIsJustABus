## ADDED Requirements

### Requirement: Staff consult validation activity in the web application

The web application SHALL let staff filter validation activity by ticket, ticket type, line, trip, stop and a period of Lisbon dates, SHALL show the accepted and rejected totals of the whole selection, and SHALL list the validations with their decision, reason, stop and time in Lisbon, paged with the history's cursor.
Implements: FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-DAT-03, NFR-COM-05

#### Scenario: Staff filter validations by line and period

- **WHEN** staff filter by a line and the period `2026-12-07` to `2026-12-07`
- **THEN** Ticketing receives the line, `from` and `until` as the Lisbon day's bounds in UTC, and the screen shows the totals and each validation, with a rejection's reason

#### Scenario: Staff load the next page

- **WHEN** Ticketing answers with a `next_cursor` and staff choose "Load more"
- **THEN** Ticketing receives the cursor with the same filters and limit, and the totals stay those of the whole selection

#### Scenario: Ticketing is down

- **WHEN** the validation read answers `503` twice
- **THEN** the screen shows that the data could not be loaded, with the correlation id and a retry

#### Scenario: The session expired

- **WHEN** Ticketing answers the validation read with `401`
- **THEN** the session ends and the screen asks the user to sign in again
