# ticketing Specification

## Purpose
Define the durable records owned by Ticketing and the interface used by Web to access those records.

## Requirements

### Requirement: Ticketing persistence boundary

Ticketing SHALL create its domain tables through an additive, versioned migration in its own database, preserving existing trip snapshots and processed event identifiers.
Implements: NFR-ARC-04, NFR-DEP-08

#### Scenario: Upgrade an existing installation
- **GIVEN** a Ticketing database containing a trip snapshot and a processed event
- **WHEN** migrations run twice
- **THEN** the existing rows survive and each migration is recorded once.

#### Scenario: Duplicate purchase issuance
- **WHEN** two transactions attempt to link different tickets to one purchase
- **THEN** at most one ticket commits.

#### Scenario: Invalid reference
- **WHEN** an issued ticket references a missing local type revision
- **THEN** PostgreSQL rejects the write.

### Requirement: Versioned Ticketing interfaces

The repository SHALL provide a machine-readable v1 Ticketing API for consulting and managing ticket types, purchasing and consulting tickets, validating tickets, reading validation history and consulting occupancy, with independently verifiable examples and references to the Core interfaces consumed.
Implements: NFR-COM-03, NFR-TST-04, NFR-ARC-04

#### Scenario: Web consumes the interface
- **WHEN** the contract suite resolves the OpenAPI schemas and checks operation examples
- **THEN** each documented success and error example matches the corresponding response schema.

#### Scenario: Access restrictions are explicit
- **WHEN** a client inspects staff and passenger-specific operations
- **THEN** the contract requires bearer authentication, declares 401 for a missing token, 403 for staff role violations and scopes passenger data to the verified subject.

#### Scenario: Retried request
- **WHEN** a client consults the purchase or validation contract
- **THEN** the required idempotency key and the response to an identical retry are documented.

#### Scenario: Trip backfill fails
- **WHEN** validation needs an unknown trip and Core cannot be reached within the backfill budget
- **THEN** the contract specifies a 503 dependency error and no consumed journey.

### Requirement: Staff maintain ticket types

Ticketing SHALL accept authenticated staff creation and full replacement of ticket type configurations and preserve previously issued terms. Staff creation SHALL require a nonempty Idempotency-Key scoped to the authenticated staff account.
Implements: FR-TKT-01, FR-TKT-09, NFR-SEC-01, NFR-COM-06

#### Scenario: Publish and revise
- **WHEN** staff creates a valid type and subsequently changes its price
- **THEN** creation returns 201 with a stable UUID and revision 1, replacement returns 200 with the new terms, and an existing purchase still refers to its original revision.

#### Scenario: Retry after a lost creation response
- **WHEN** the same staff account repeats the same valid request with the same key, including concurrent submissions or a retry after the type changes
- **THEN** both receive the original 201 representation and only one type and first revision are created.

#### Scenario: Missing key or conflicting reuse
- **WHEN** an authorized caller omits the key or supplies an empty key
- **THEN** the service returns 400 INVALID_INPUT.
- **WHEN** that caller reuses a committed key with different terms
- **THEN** the service returns 409 IDEMPOTENCY_CONFLICT and the catalogue is unchanged.

#### Scenario: Interrupted creation
- **WHEN** a database outage interrupts creation after the parent insert and before the first revision commits
- **THEN** the response is 503 DEPENDENCY_UNAVAILABLE and the parent, revision and request record are all absent after recovery.
- **WHEN** staff retries the same key after recovery
- **THEN** exactly one complete type is created.

#### Scenario: Catalogue input boundaries
- **WHEN** name or conditions contain only whitespace, price in cents falls outside 0 through 2147483647, or validity in minutes or permitted journeys falls outside 1 through 2147483647
- **THEN** POST and PUT return 400 INVALID_INPUT; the inclusive endpoints of each numeric range are valid with otherwise valid fields.

#### Scenario: Disable and repeat
- **WHEN** staff sets an existing type inactive and repeats the identical PUT
- **THEN** both calls return the same representation and the second creates no extra revision.

#### Scenario: Invalid configuration
- **WHEN** a staff request supplies invalid price, currency, validity, journeys, name, conditions or active flag
- **THEN** Ticketing returns 400 INVALID_INPUT and commits no partial configuration.

#### Scenario: Missing authorization
- **WHEN** credentials are missing or invalid, or the verified subject is a passenger
- **THEN** the former returns 401 AUTHENTICATION_REQUIRED and the latter returns 403 FORBIDDEN, without changing catalogue data.

#### Scenario: Concurrent staff updates
- **WHEN** two different commercial changes to one type commit concurrently
- **THEN** each is preserved as a distinct revision and readers see complete committed terms.

#### Scenario: Missing type
- **WHEN** staff replaces a well-formed unknown type ID
- **THEN** Ticketing returns 404 NOT_FOUND.

#### Scenario: Publish an existing type with no revision
- **WHEN** staff sends a valid replacement for an existing type that has no commercial revision
- **THEN** Ticketing publishes revision 1 under its existing ID and an identical retry returns the same revision.

#### Scenario: Database lock timeout
- **WHEN** another transaction holds a lock beyond the catalogue statement timeout
- **THEN** Ticketing returns 503 DEPENDENCY_UNAVAILABLE and rolls back the interrupted write. A retry can succeed after the lock is released.

#### Scenario: Exact monetary input and text storage
- **WHEN** a price contains a fractional cent or a name or conditions field contains a NUL character
- **THEN** both creation and replacement return 400 INVALID_INPUT and leave the stored configuration unchanged.

### Requirement: Passengers consult available ticket types

Ticketing SHALL expose the current price, currency, validity, usage conditions and permitted journeys of active types through its public list and detail operations.
Implements: FR-TKT-02

#### Scenario: Browse the catalogue
- **WHEN** a visitor lists types or requests an active type without credentials
- **THEN** the list contains each active type once with its latest terms and detail returns the same representation.

#### Scenario: Empty or unavailable
- **WHEN** the catalogue has no active types
- **THEN** the list returns 200 with an empty array, and detail for an inactive or unknown ID returns 404 NOT_FOUND.

### Requirement: Passenger acquisition with simulated payment

Ticketing SHALL authenticate the passenger, price the purchase from the selected active revision and issue a unique, non-guessable ticket only on simulated approval.
Implements: FR-TKT-03, FR-TKT-04, FR-TKT-08, NFR-SEC-01

#### Scenario: Approved purchase
- **WHEN** a passenger purchases an available type and payment is approved
- **THEN** the API returns 201 with the purchase and ticket UUIDs. The completed purchase records the verified account, revision, amount and currency. The issued ticket belongs to that account and starts with that revision's journey allowance and validity in elapsed minutes from issuance in UTC.

#### Scenario: Declined purchase
- **WHEN** the local simulator declines a valid purchase
- **THEN** the API returns 422 PAYMENT_DECLINED, retains a failed purchase and issues zero tickets.

#### Scenario: Unauthorized caller or invalid input
- **WHEN** a request has missing or invalid credentials, or the verified role is staff
- **THEN** the API returns 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN respectively, before payment or persistence.
- **WHEN** a verified passenger omits the key or submits invalid input, including a client-supplied account or price
- **THEN** the API returns 400 INVALID_INPUT and records no purchase.

#### Scenario: Unavailable type
- **WHEN** a new intent selects an unknown type or an existing type unavailable for purchase
- **THEN** the API returns 404 NOT_FOUND for an unknown ID or 422 TICKET_TYPE_UNAVAILABLE for an unavailable type. Payment is never attempted.

### Requirement: Purchase retries preserve the payment outcome

Ticketing SHALL scope purchase keys to the verified account, preserve committed outcomes and apply each purchase's simulated payment and issuance atomically.
Implements: FR-TKT-05, NFR-REL-01

#### Scenario: Concurrent submissions and lost responses
- **WHEN** identical purchases arrive concurrently or a passenger retries after response loss, restart, catalogue revision or deactivation
- **THEN** the original 201 identifiers or 422 decline are returned. The committed purchase, payment decision and ticket count stay the same.

#### Scenario: Key scope and conflict
- **WHEN** the same account submits a different ticket type under a committed key
- **THEN** the API returns 409 IDEMPOTENCY_CONFLICT and preserves the original purchase.
- **WHEN** a different passenger submits the same key
- **THEN** their intent is processed independently and only their own result is returned.

#### Scenario: Interrupted issuance
- **WHEN** the database becomes unavailable before the purchase and ticket can commit together
- **THEN** the API returns 503 DEPENDENCY_UNAVAILABLE with no partial purchase or ticket. After recovery, the same key can complete exactly once.

### Requirement: Passengers consult their own tickets

Ticketing SHALL list and return only tickets held by the authenticated passenger. Responses SHALL include the ticket identifier, purchased ticket type and revision, effective state, remaining journeys and UTC validity window.
Implements: FR-TKT-06, NFR-SEC-01, NFR-COM-05

#### Scenario: List or read held tickets
- **WHEN** a passenger requests their tickets or the detail of a ticket they hold
- **THEN** the API returns 200 with the requested records, including expired and exhausted tickets. A passenger with no tickets receives an empty list.

#### Scenario: Reject unauthorized access
- **WHEN** the token is missing or invalid, or the verified role is staff
- **THEN** the API returns 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.
- **WHEN** an authenticated passenger requests a ticket with an unknown identifier or held by a different account
- **THEN** both requests return the same 404 NOT_FOUND response.

#### Scenario: Storage unavailable
- **WHEN** Ticketing cannot read its database within the storage deadline
- **THEN** the API returns 503 DEPENDENCY_UNAVAILABLE without a partial result. The passenger can retry without changing any ticket.

### Requirement: Ticket validity and lifecycle

Ticketing SHALL consider an issued ticket usable only when it has remaining journeys and the current instant is at or after the validity start and before its end. The lifecycle policy SHALL reject journey consumption for an unusable ticket. Retrieval SHALL derive the effective state without altering the ticket.
Implements: FR-TKT-07, NFR-DAT-03

#### Scenario: Issuance and expiry
- **WHEN** a ticket is issued with remaining journeys
- **THEN** its state is issued and it is usable from the start of its validity window.
- **WHEN** the validity end is reached with journeys remaining
- **THEN** retrieval reports expired and the ticket cannot return to issued.

#### Scenario: Exhaustion
- **WHEN** the remaining journey count is zero
- **THEN** retrieval reports exhausted, including after the validity end. An exhausted ticket cannot return to issued.

#### Scenario: Consume a journey
- **WHEN** the lifecycle policy applies a journey to a usable ticket
- **THEN** the result has one fewer remaining journey and becomes exhausted if the journey was the last.
- **WHEN** the ticket is expired, exhausted or before its validity start
- **THEN** the lifecycle policy rejects the transition and leaves the original ticket intact.

#### Scenario: UTC boundaries across local time changes
- **WHEN** a purchased validity window crosses midnight or a daylight-saving transition in Europe/Lisbon
- **THEN** usability and effective state are determined by the same UTC start and end instants.
