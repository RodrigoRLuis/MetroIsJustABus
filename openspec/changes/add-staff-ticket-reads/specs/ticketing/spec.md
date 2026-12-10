## MODIFIED Requirements

### Requirement: Versioned contract for staff ticket consultation

Ticketing SHALL serve staff-only list and detail operations in v1. The list SHALL accept account UUID, ticket type UUID, effective `state` and purchase time filters, and paginate in descending purchase time and ticket UUID order using an opaque cursor.
Implements: FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03

#### Scenario: Staff browse or look up tickets
- **WHEN** staff with a locally verified token use the two read-only admin ticket paths to consult tickets across passenger accounts
- **THEN** the list returns `items` and `next_cursor`, and the detail exposes the ticket UUID, purchased type and revision, owner UUID, state, purchase time, validity and remaining journeys.

#### Scenario: Unauthorized staff consultation
- **WHEN** a request lacks a valid token or has the passenger role
- **THEN** Ticketing returns 401 `AUTHENTICATION_REQUIRED` or 403 `FORBIDDEN`, respectively.

#### Scenario: Purchase bounds across time changes
- **WHEN** a purchase period spans the Lisbon clock change, such as from `2026-10-25T01:30:00+01:00` until `2026-10-25T01:30:00+00:00`, or crosses local midnight
- **THEN** Ticketing compares purchase timestamps by UTC instant, includes the start and excludes the end.

#### Scenario: Cursor reused with a different query
- **WHEN** the caller changes any filter or the limit and submits the previous cursor
- **THEN** Ticketing returns 400 `INVALID_INPUT`. Omitting the cursor starts a new listing.

#### Scenario: Invalid filters or purchase period
- **WHEN** the request has malformed filters, a malformed detail UUID, or `until` at or before `from`
- **THEN** Ticketing returns 400 `INVALID_INPUT`.

#### Scenario: Unknown tickets or unavailable reads
- **WHEN** a valid ticket UUID is unknown or Ticketing storage fails
- **THEN** Ticketing returns 404 `NOT_FOUND` for the detail operation or 503 `DEPENDENCY_UNAVAILABLE` for either operation, respectively.

#### Scenario: Listing spans multiple pages with purchase time ties
- **WHEN** multiple matching tickets have the same purchase time and the page cannot hold them all
- **THEN** the ticket UUID breaks the tie, and following the cursor returns the next matching tickets with a null cursor on the final page.

#### Scenario: Filter by effective state
- **WHEN** staff filter issued tickets by state
- **THEN** the query uses the same expiry and exhaustion rules as passenger reads at the request instant.
