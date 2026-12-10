## MODIFIED Requirements

### Requirement: Versioned contract for staff ticket type discovery

Ticketing SHALL serve its staff-only list at `GET /api/v1/admin/ticket-types`. By default the list SHALL include active and inactive types in ascending ticket type UUID order. An optional `active` boolean SHALL filter that result. The public catalogue SHALL remain scoped to active types with a published revision.
Implements: FR-TKT-01, FR-TKT-02, FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05

#### Scenario: Staff discover inactive types
- **WHEN** authenticated staff request the unfiltered catalogue
- **THEN** it returns active and inactive type IDs, the latest published revision where one exists, and only the ID, active flag and null revision where none exists.

#### Scenario: Unauthorized catalogue discovery
- **WHEN** a request lacks a valid token or has the passenger role
- **THEN** Ticketing returns 401 `AUTHENTICATION_REQUIRED` or 403 `FORBIDDEN`, respectively.

#### Scenario: Invalid filter or unavailable catalogue
- **WHEN** the active filter is malformed or the catalogue cannot be read within its storage budget
- **THEN** Ticketing returns 400 `INVALID_INPUT` or 503 `DEPENDENCY_UNAVAILABLE`, respectively.

#### Scenario: Staff filter catalogue availability
- **WHEN** staff supply a single `active=true` or `active=false` query value
- **THEN** only matching types are returned, with an empty array if none match.

#### Scenario: Public catalogue filters unavailable types
- **WHEN** a visitor reads the public catalogue
- **THEN** inactive types and types without a published revision are absent.
