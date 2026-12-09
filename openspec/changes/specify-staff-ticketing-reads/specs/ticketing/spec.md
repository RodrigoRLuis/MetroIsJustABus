## ADDED Requirements

### Requirement: Versioned contract for staff ticket consultation

The repository SHALL define staff-only ticket list and detail operations in Ticketing v1. The list SHALL define filters for account UUID, ticket type UUID, effective ticket state via `state` and purchase time, ordered by purchase time descending and ticket UUID descending, with an opaque cursor.
Implements: FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03

#### Scenario: Staff browse or look up tickets
- **WHEN** staff with a locally verified token use the two read-only admin ticket paths to consult tickets across passenger accounts
- **THEN** the list returns `items` and `next_cursor`, and the detail exposes the ticket UUID, purchased type and revision, owner UUID, state, purchase time, validity and remaining journeys.

#### Scenario: Unauthorized staff consultation
- **WHEN** a request lacks a valid token or has the passenger role
- **THEN** the contract specifies 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.

#### Scenario: Purchase bounds across time changes
- **WHEN** a purchase period spans the Lisbon clock change, such as from `2026-10-25T01:30:00+01:00` until `2026-10-25T01:30:00+00:00`, or crosses local midnight
- **THEN** the contract compares purchase timestamps by UTC instant, includes the start and excludes the end.

#### Scenario: Cursor reused with a different query
- **WHEN** the caller changes any filter or the limit and submits the previous cursor
- **THEN** the contract specifies 400 INVALID_INPUT. Omitting the cursor starts a new listing.

#### Scenario: Invalid filters or purchase period
- **WHEN** the request has malformed filters or `until` is at or before `from`
- **THEN** the contract specifies 400 INVALID_INPUT.

#### Scenario: Unknown tickets or unavailable reads
- **WHEN** a valid ticket UUID is unknown or Ticketing storage fails
- **THEN** the contract specifies 404 NOT_FOUND for the detail operation or 503 DEPENDENCY_UNAVAILABLE for either operation, respectively.

### Requirement: Versioned contract for staff ticket type discovery

The repository SHALL define a staff-only ticket type list that includes inactive types by default and supports an optional active filter. The public catalogue SHALL remain scoped to active types.
Implements: FR-TKT-01, FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05

#### Scenario: Staff discover inactive types
- **WHEN** Web builds against the staff catalogue
- **THEN** the contract includes active and inactive type IDs, the latest published revision where one exists, and a distinct shape for a type without a published revision.

#### Scenario: Unauthorized catalogue discovery
- **WHEN** a request lacks a valid token or has the passenger role
- **THEN** the contract specifies 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.

#### Scenario: Invalid filter or unavailable catalogue
- **WHEN** the active filter is malformed or the catalogue cannot be read within its storage budget
- **THEN** the contract specifies 400 INVALID_INPUT or 503 DEPENDENCY_UNAVAILABLE, respectively.
