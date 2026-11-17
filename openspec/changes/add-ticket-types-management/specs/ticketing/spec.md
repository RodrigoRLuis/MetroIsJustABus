# Ticketing Spec Delta

## Purpose

Let staff maintain ticket types and passengers consult their terms, preserving immutable terms for future ticket issuance within Ticketing's data boundary.

## ADDED Requirements

### Requirement: Staff create and maintain ticket types

Ticketing SHALL let staff create, inspect and replace ticket type definitions, including name, price, validity duration, conditions of use, permitted journeys and active state, through versioned admin endpoints.

Implements: FR-TKT-01

#### Scenario: Staff create a complete ticket type
- **WHEN** staff POST a valid definition with `is_active` true and an unused `Idempotency-Key` to `/api/v1/admin/ticket-types`
- **THEN** the response is 201 with a Location header, random UUID ticket type and revision IDs, version 1, all submitted terms and UTC creation time
- **AND** the new active definition can be read by staff and passengers.

#### Scenario: Staff replace terms and availability
- **WHEN** staff PUT a complete definition and matching `expected_version` to `/api/v1/admin/ticket-types/{ticket_type_id}`
- **THEN** the response is 200 with the new current revision and incremented version
- **AND** setting `is_active` false removes it from passenger consultation while staff can inspect it; setting true restores availability.

#### Scenario: Unauthorized maintenance
- **WHEN** any admin list, detail, creation or replacement operation lacks valid authentication or uses a non-staff principal
- **THEN** it returns 401 `AUTHENTICATION_REQUIRED` or 403 `STAFF_ROLE_REQUIRED`, respectively, before business logic or persistence is called.

#### Scenario: Concurrent replacements
- **WHEN** two staff replacements submit the same current `expected_version`
- **THEN** exactly one commits and the other returns 409 `TICKET_TYPE_VERSION_CONFLICT`
- **AND** no intermediate or orphan revision becomes visible.

### Requirement: Public consultation of available ticket types

Ticketing SHALL expose public list and detail endpoints for active current ticket types, including their price, validity duration, conditions and permitted journeys, without exposing inactive definitions or internal retry records.

Implements: FR-TKT-02

#### Scenario: Passenger consults available terms
- **WHEN** a passenger GETs `/api/v1/ticket-types` and an active `/api/v1/ticket-types/{ticket_type_id}` without credentials
- **THEN** both return 200 with the complete current terms
- **AND** the list uses `items`, `limit`, `offset`, `total`, ordered by creation time then ticket type UUID, with default limit 20, maximum 100, and default offset 0.

#### Scenario: Empty and unavailable catalogue entries
- **WHEN** no types are active or a requested UUID is absent or inactive
- **THEN** the list returns 200 with empty `items` and total 0, or detail returns 404 `TICKET_TYPE_NOT_FOUND`, respectively
- **AND** public query parameters cannot enable inactive records.

#### Scenario: Public reader attempts staff access
- **WHEN** a catalogue reader tries an admin operation without credentials or with a passenger token
- **THEN** it receives 401 `AUTHENTICATION_REQUIRED` or 403 `STAFF_ROLE_REQUIRED`, respectively.

#### Scenario: Catalogue does not depend on Core or the broker
- **WHEN** Core, RabbitMQ or notification is unavailable after Ticketing has started with its local JWT trust configuration
- **THEN** consultation and authorized maintenance continue using Ticketing's database without calling those components.

### Requirement: Local authentication and staff authorization

Ticketing SHALL verify admin JWTs and staff roles locally before business logic using a profile agreed with the Core Backend owner; unverifiable credentials SHALL never grant access.

Implements: FR-ACC-02, FR-ACC-04, NFR-SEC-01

#### Scenario: Valid staff token
- **WHEN** an admin request carries a JWT satisfying the agreed cryptographic, issuer, audience, time and role checks
- **THEN** Ticketing permits the requested operation subject to its input and domain rules.

#### Scenario: Invalid authentication
- **WHEN** an admin token is missing, malformed, expired, not yet valid, tampered with, signed by an untrusted key or has disallowed algorithm, issuer or audience
- **THEN** the response is 401 `AUTHENTICATION_REQUIRED` and reveals no token or cryptographic details.

#### Scenario: Invalid authorization
- **WHEN** a cryptographically valid token has a passenger, missing, unknown or wrongly typed role
- **THEN** the response is 403 `STAFF_ROLE_REQUIRED` and no repository method is called.

#### Scenario: Verification cannot be configured
- **WHEN** the agreed mandatory verification configuration is absent or invalid at startup
- **THEN** Ticketing fails startup with a sanitized configuration error rather than enabling an authentication bypass
- **AND** it makes no runtime authentication call to Core.

### Requirement: Validated definitions and stable errors

Ticketing SHALL reject malformed requests with 400 `INVALID_REQUEST`, invalid domain values with 422 `INVALID_TICKET_TYPE`, absent resources with 404 `TICKET_TYPE_NOT_FOUND`, and duplicate normalized names with 409 `TICKET_TYPE_NAME_CONFLICT`, using the shared error envelope and correlation ID.

Implements: FR-TKT-01, FR-TKT-02, NFR-SEC-08, NFR-OBS-03

#### Scenario: Invalid request structure
- **WHEN** a request has malformed/non-object JSON, missing or unknown fields, wrong types including booleans for integers, malformed UUID, invalid pagination, invalid idempotency header, or non-JSON mutation content
- **THEN** it returns 400 `INVALID_REQUEST` with `error.code`, `error.message`, `error.correlation_id` and matching `X-Correlation-Id`
- **AND** no mutation occurs; client-supplied correlation IDs are echoed and absent ones are generated.

#### Scenario: Invalid ticket type terms
- **WHEN** name or conditions are blank or exceed 120 or 4000 characters, amount is outside 0..2147483647, currency is not three uppercase ASCII letters, or validity seconds or permitted journeys are outside 1..2147483647
- **THEN** the mutation returns 422 `INVALID_TICKET_TYPE` without changing any data
- **AND** terms are plain text; floating point prices, calendar validity, and unlimited journeys are not accepted representations.

#### Scenario: Duplicate name including inactive types
- **WHEN** creation or replacement would reuse another type's name after trimming and ASCII case folding, including an inactive type's name
- **THEN** it returns 409 `TICKET_TYPE_NAME_CONFLICT` enforced under concurrent requests as well as sequential ones.

#### Scenario: Missing staff resource
- **WHEN** staff GET or PUT a well-formed but unknown ticket type UUID
- **THEN** it returns 404 `TICKET_TYPE_NOT_FOUND` in the same error envelope.

### Requirement: Immutable terms for future issued tickets

Ticketing SHALL retain every committed revision unchanged and make maintenance affect only the current revision. Future issuance SHALL bind tickets to an immutable revision or equivalent immutable snapshot; it SHALL NOT derive issued terms from the mutable current selection.

Implements: FR-TKT-09, FR-TKT-01, NFR-DAT-01

#### Scenario: Terms survive replacement and deactivation
- **WHEN** a definition's price, validity, conditions, journeys, name or active state changes
- **THEN** the preceding revision remains byte-for-byte equivalent in its stored terms, and only subsequent catalogue reads select the new revision
- **AND** a test reference pinned to the preceding revision still resolves those terms after process restart.

#### Scenario: Historical revision cannot be overwritten or deleted
- **WHEN** application persistence attempts to change or delete a committed revision or maintenance tries to hard-delete a ticket type
- **THEN** the revision write is rejected and no hard-delete API exists
- **AND** inactive types and revisions remain retained with no automatic purge in this change.

### Requirement: Explicit elapsed validity and UTC metadata

Ticketing SHALL store and return validity as positive `validity_duration_seconds` and metadata instants as UTC ISO 8601, without computing activation or expiry for tickets or interpreting the duration as a calendar day.

Implements: FR-TKT-01, FR-TKT-02, NFR-DAT-03

#### Scenario: Daylight-saving boundaries
- **WHEN** a 86400-second type is created or consulted across either Europe/Lisbon daylight-saving transition
- **THEN** its duration remains exactly 86400 seconds and its metadata represents unambiguous UTC instants.

#### Scenario: Midnight and late service-day times
- **WHEN** the same type is consulted before and after midnight or alongside a trip whose service time exceeds 24:00
- **THEN** the stored duration and availability do not reset or change with the local date or trip service time
- **AND** the catalogue does not call trip backfill to interpret ticket terms.

### Requirement: Safe creation retries

Ticketing SHALL require a bounded `Idempotency-Key` for staff creation, atomically persist the original successful result with its request identity, replay the same result for matching retries and reject key reuse with different input using 409 `IDEMPOTENCY_KEY_CONFLICT`.

Implements: FR-TKT-01, NFR-COM-06

#### Scenario: Lost response and concurrent retry
- **WHEN** the same authenticated staff principal retries the same creation key and normalized payload after a lost response, concurrently, or after restart
- **THEN** exactly one type and initial revision exist and every successful response returns the original 201 body and Location
- **AND** each response uses its own request correlation ID header.

#### Scenario: Key reused for another definition
- **WHEN** the same staff principal reuses a successful creation key with different normalized input
- **THEN** it returns 409 `IDEMPOTENCY_KEY_CONFLICT` with no further mutation.

#### Scenario: Retry state cannot bypass authorization
- **WHEN** replay is requested without a valid staff principal or by another principal
- **THEN** normal authentication/authorization runs first and retry records are never disclosed across principal scopes.

### Requirement: Owned durable and atomic persistence

Ticketing SHALL persist catalogue changes and retry records atomically in its own PostgreSQL database, preserve committed data across restarts, and return 503 `TICKETING_DATABASE_UNAVAILABLE` for unavailable or timed-out database operations without exposing partial writes.

Implements: NFR-ARC-04, NFR-REL-04, NFR-COM-05, FR-TKT-01, FR-TKT-02

#### Scenario: Database unavailable or timed out
- **WHEN** a catalogue read or mutation cannot connect to PostgreSQL or exceeds its configured database deadline
- **THEN** it returns 503 `TICKETING_DATABASE_UNAVAILABLE` in the correlated error envelope with no partial transaction committed
- **AND** after recovery a lost-response creation can be reconciled using its original idempotency key.

#### Scenario: Failure within a mutation
- **WHEN** persistence fails between inserting a revision and advancing the current definition or recording a creation result
- **THEN** the entire transaction rolls back and the previous catalogue state remains authoritative.

#### Scenario: Durable restart
- **WHEN** Ticketing and its PostgreSQL container restart without deleting the named database volume
- **THEN** committed current definitions, historical revisions and successful creation retry results remain available.

### Requirement: Compatible versioned migrations

Ticketing SHALL apply versioned additive migrations without editing released migrations, track applied versions and checksums, and preserve previous-release operation and existing trip-read-model data when migrating an empty or foundation database.

Implements: NFR-DEP-08, NFR-REL-04, NFR-DAT-01

#### Scenario: Fresh install upgrade and rerun
- **WHEN** migration runs on an empty database, a database with only foundation tables, or an already migrated database
- **THEN** it creates or preserves the correct catalogue schema once, preserves existing foundation rows, and records versions without duplicate application.

#### Scenario: Failed or concurrent migration
- **WHEN** a migration fails, two runners start concurrently, or an applied file checksum differs
- **THEN** only one runner applies each version, a failed version and its ledger entry roll back together, and checksum drift fails explicitly
- **AND** the application does not serve requests against a partially applied schema.

#### Scenario: Application rollback
- **WHEN** the previous application image is restored after the additive migration
- **THEN** its health/version and existing foundation functionality continue with the new tables retained, without deleting catalogue data.

### Requirement: Contract-first independently verified delivery

The change SHALL specify Ticketing HTTP requests, responses and security in OpenAPI before endpoints, and provide traceable unit, real-PostgreSQL integration, HTTP contract and deployed-API acceptance verification, including failure and recovery scenarios.

Implements: NFR-COM-03, NFR-TST-01, NFR-TST-02, NFR-TST-03, NFR-TST-04, NFR-TST-06, NFR-TST-07, NFR-TST-09, NFR-MNT-01

#### Scenario: Requirement-linked acceptance
- **WHEN** the documented validation suites run against a deployed Ticketing container and real PostgreSQL
- **THEN** named tests independently verify FR-TKT-01, FR-TKT-02, FR-ACC-02 and FR-ACC-04, and revision preservation prepares FR-TKT-09 without implementing issuance
- **AND** tests verify every failure scenario and record commands/results rather than treating generated artifacts or skipped tests as proof.

#### Scenario: Contract mismatch
- **WHEN** an implementation returns a response or accepts input inconsistent with the versioned OpenAPI document
- **THEN** the contract suite fails with the operation and mismatch identified, including errors and authentication responses.
