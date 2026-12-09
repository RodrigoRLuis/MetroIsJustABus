## ADDED Requirements

### Requirement: Staff list and read disruptions in the web application

The web application SHALL let staff list disruptions in every status, filtered by status and line and paged with the list's cursor, and SHALL show one disruption with its window in Lisbon time, its scope and the trips it affected. It SHALL show these screens only to the role `staff`, and SHALL treat core's answer as the authority on the role.
Implements: FR-DIS-02, FR-ACC-04, NFR-SEC-01, NFR-DAT-03

#### Scenario: Staff list resolved disruptions as history

- **WHEN** staff open the disruption list and filter it by the status `resolved`
- **THEN** core receives `status=resolved` with the staff token, and the list shows each resolved disruption with its type, status and window

#### Scenario: Staff load the next page

- **WHEN** core answers a page with a `next_cursor` and staff choose "Load more"
- **THEN** core receives that cursor with the same filters, and the list keeps the first page and adds the next

#### Scenario: Core is down

- **WHEN** the disruption list read times out or answers `503` twice
- **THEN** the screen shows that the data could not be loaded, with the correlation id and a retry, and the staff menu keeps working

#### Scenario: A passenger opens the disruption screens

- **WHEN** a user signed in with role `passenger` opens `/staff/disruptions`
- **THEN** the screen shows that a staff account is required, and no request is sent to core

### Requirement: Staff register a disruption in the web application

The web application SHALL let staff register a disruption with its type, passenger-facing description, a start and an optional end typed in Lisbon time, and the scope its type allows. It SHALL check the form before sending, SHALL offer a preview of what the disruption would affect, and SHALL send each registration with an `Idempotency-Key` kept for the unchanged draft.
Implements: FR-DIS-01, FR-ACC-04, NFR-COM-05, NFR-COM-06, NFR-DAT-03

#### Scenario: Staff register a line cancellation

- **WHEN** staff register a cancellation of a line with a description and a window, after previewing it
- **THEN** core receives the preview and then the registration with `line_ids`, the window as UTC instants and an `Idempotency-Key`, and the screen confirms the registration

#### Scenario: The form asks for the type's scope

- **WHEN** staff choose a delay, a cancellation or a diversion
- **THEN** the form asks for one trip with a starting stop and minutes, for lines or trips, or for lines with the stops not served and optional alternatives

#### Scenario: The form breaks a rule

- **WHEN** the description is empty, the end is not after the start, or the type's scope is missing
- **THEN** the screen names the problem and sends nothing

#### Scenario: A time that does not exist in Lisbon

- **WHEN** staff type a start of `01:30` on the day Lisbon moves its clocks forward
- **THEN** the screen says that time does not exist in Lisbon and sends nothing

#### Scenario: A window across the clock change

- **WHEN** staff type a start of `00:30` and an end of `03:00` on the day Lisbon moves its clocks forward
- **THEN** core receives `00:30Z` and `02:00Z`

#### Scenario: The registration is not confirmed

- **WHEN** core does not answer a registration in time
- **THEN** the screen says the registration was not confirmed, reloads the list and offers to send it again, and sending it again reuses the same `Idempotency-Key`

#### Scenario: Core rejects the scope

- **WHEN** core answers `422 INVALID_DISRUPTION_SCOPE`
- **THEN** the screen says the scope does not fit the type and keeps the input

#### Scenario: Core rejects the role on registration

- **WHEN** core answers a registration with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required

### Requirement: Staff update, resolve and withdraw a disruption in the web application

The web application SHALL let staff change the description, end and, for a delay, the minutes of a disruption that is neither resolved nor withdrawn, and resolve or withdraw it after confirming. It SHALL show a resolved or withdrawn disruption as read-only.
Implements: FR-DIS-02, NFR-COM-05, NFR-COM-06

#### Scenario: Staff extend a disruption

- **WHEN** staff change the end of an active disruption
- **THEN** core receives only the changed fields as UTC instants, and the screen shows the disruption as core returns it

#### Scenario: Staff resolve a disruption

- **WHEN** staff confirm the resolution of an active disruption
- **THEN** core receives the resolution, and the screen shows the disruption as resolved and read-only

#### Scenario: The disruption was closed meanwhile

- **WHEN** core answers a resolution or a withdrawal with `422 DISRUPTION_CLOSED`
- **THEN** the screen says the disruption is already closed and reloads it

#### Scenario: Another staff member changes it at the same time

- **WHEN** core answers an update with `409 CONCURRENT_CHANGE`
- **THEN** the screen says nothing was changed and offers to send it again

#### Scenario: The session expired

- **WHEN** core answers an update with `401`
- **THEN** the session ends and the screen asks the user to sign in again
