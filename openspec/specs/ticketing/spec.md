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

### Requirement: Passenger web screens for ticket types

The web application SHALL list the available ticket types with name, price, validity, permitted journeys and conditions from Ticketing's public list, without sending a token, in `en` or `pt` and on phone-width screens.
Implements: FR-TKT-02, NFR-USA-01, NFR-USA-04

#### Scenario: Visitor browses ticket types

- **WHEN** anyone opens the tickets screen
- **THEN** the client calls `GET /api/v1/ticket-types` without an `Authorization` header and shows each type's name, price in its currency, validity, permitted journeys and conditions

#### Scenario: Ticketing unavailable for the ticket types

- **WHEN** the ticket type read fails after its retry with `503`, a timeout or a gateway error
- **THEN** the section shows a translated message with the `correlation_id` and a retry action, and the rest of the application keeps working

### Requirement: Passenger web purchase with simulated payment and safe retries

The web application SHALL let a signed-in passenger buy a ticket type after confirming its price, sending one `Idempotency-Key` per purchase intent with a 4 s timeout and no automatic retry, keeping the key per account until Ticketing gives a definitive outcome, and reusing it only when the passenger retries.
Implements: FR-TKT-03, FR-TKT-04, FR-TKT-05, NFR-SEC-01, NFR-COM-05, NFR-COM-06

#### Scenario: Approved purchase

- **WHEN** a signed-in passenger confirms the price of a type and Ticketing answers `201`
- **THEN** the client sent `POST /api/v1/purchases` with the passenger's token, a new `Idempotency-Key` and only `ticket_type_id`, the screen says the ticket was purchased and the ticket list reloads

#### Scenario: Declined payment

- **WHEN** Ticketing answers `422 PAYMENT_DECLINED`
- **THEN** the screen says the payment was declined and no ticket was issued, and a new attempt uses a new key

#### Scenario: Type no longer available

- **WHEN** Ticketing answers `422 TICKET_TYPE_UNAVAILABLE` or `404`
- **THEN** the screen says the type is no longer available and reloads the type list

#### Scenario: Lost response, timeout or Ticketing down

- **WHEN** the purchase times out, fails on the network or receives `502`, `503` or `504`
- **THEN** the client does not retry by itself, the screen says the purchase could not be confirmed and that retrying is safe, and Retry sends the same key and type

#### Scenario: Unconfirmed purchase cannot be dismissed

- **WHEN** a purchase is unconfirmed and the passenger tries to buy again, including the same type
- **THEN** no new key is created: the only purchase action is Retry with the saved key, and Buy is available again only after Ticketing answers with a definitive outcome

#### Scenario: Reload during an unconfirmed purchase

- **WHEN** the passenger reloads the screen before the outcome of a purchase is known
- **THEN** the same account is offered the retry with the saved key, and another account is not

#### Scenario: Another account buys on the same tab

- **WHEN** a passenger has an unconfirmed purchase and another passenger signs in on the same tab and buys a ticket
- **THEN** the first passenger's saved intent is kept, and after signing back in they are offered the retry with the original key

#### Scenario: Not signed in or not a passenger

- **WHEN** a visitor or a staff member opens the tickets screen
- **THEN** no purchase can start: each type offers the visitor a Buy link, named "Buy" with the type and "(sign in first)", that opens the sign-in screen, and staff see no Buy and are told that buying needs a passenger account

#### Scenario: Session rejected during a purchase

- **WHEN** Ticketing answers the purchase with `401`
- **THEN** the session ends with the "session expired" notice and the intent stays saved for the same account

### Requirement: Passenger web screen for own tickets

The web application SHALL show the signed-in passenger's tickets from Ticketing with type name, state, remaining journeys, validity window in `Europe/Lisbon` and the ticket ID to present at validation, sending the passenger's token.
Implements: FR-TKT-06, FR-TKT-07, FR-TKT-08, NFR-SEC-01, NFR-DAT-03, NFR-AVL-03

#### Scenario: Passenger consults own tickets

- **WHEN** a signed-in passenger opens the tickets screen
- **THEN** the client calls `GET /api/v1/tickets` with the passenger's token and lists each ticket, newest validity first, with its type name, state, remaining journeys, validity window and ticket ID

#### Scenario: Ticket states

- **WHEN** a ticket's state is `issued`, `expired` or `exhausted`
- **THEN** it reads "Issued", "Expired" or "No journeys left", and a state outside the contract is shown as its code

#### Scenario: Validity window across a clock change

- **WHEN** a ticket is valid from before to after a Lisbon daylight-saving change
- **THEN** both ends are shown in the Lisbon local time that applies at each instant

#### Scenario: Ticket of a type no longer sold

- **WHEN** a ticket's type is not in the list of available types
- **THEN** the ticket is still listed and its type reads "Ticket type no longer sold"

#### Scenario: Own tickets unavailable

- **WHEN** the ticket read fails after its retry with `503`, a timeout or a gateway error
- **THEN** the ticket section shows a translated message with the `correlation_id` and a retry action, and the ticket types stay usable

#### Scenario: Session rejected while reading tickets

- **WHEN** Ticketing answers the ticket read with `401`
- **THEN** the session ends with the "session expired" notice

### Requirement: Staff manage ticket types in the web application

The web application SHALL let staff list ticket types including inactive ones, create a type, publish a new revision, and deactivate or reactivate a type. It SHALL check the terms before sending and SHALL send each creation with an `Idempotency-Key` kept for the unchanged draft. When Ticketing does not serve the staff list yet, it SHALL list the public catalogue instead.
Implements: FR-TKT-01, FR-TKT-09, FR-TKT-10, FR-ACC-04, NFR-COM-05, NFR-COM-06, NFR-AVL-03

#### Scenario: Staff create a ticket type

- **WHEN** staff create a type with a name, a price of `1,60` euros, a validity, permitted journeys and conditions
- **THEN** Ticketing receives the terms with a price of `160` cents in `EUR` and an `Idempotency-Key`, and the list shows the new type

#### Scenario: Staff publish a new revision

- **WHEN** staff change the price of a type
- **THEN** Ticketing receives the full terms, the screen confirms the new revision and says tickets already issued keep theirs

#### Scenario: Staff reactivate an inactive type

- **WHEN** the staff list shows an inactive type and staff reactivate it
- **THEN** Ticketing receives the type's terms with `active` set to `true`

#### Scenario: The form breaks a rule

- **WHEN** the name or conditions are blank, the price is not a positive amount of euros and cents, or the validity or journeys are not whole numbers of at least 1
- **THEN** the screen names the problem and sends nothing

#### Scenario: The creation is not confirmed

- **WHEN** Ticketing does not answer a creation in time
- **THEN** the screen says the creation was not confirmed, reloads the list and offers to send it again with the same `Idempotency-Key`

#### Scenario: The staff list is not served yet

- **WHEN** Ticketing answers the staff list with `404` or `405` without the contract's error envelope
- **THEN** the screen lists the public catalogue and says inactive types cannot be listed yet

#### Scenario: A passenger opens the ticket type screen

- **WHEN** a user signed in with role `passenger` opens `/staff/ticket-types`
- **THEN** the screen shows that a staff account is required, and no request is sent to Ticketing

### Requirement: Staff consult ticket information in the web application

The web application SHALL let staff search tickets by ticket type, owner account, state and a purchase period of Lisbon dates, paged with the search's cursor, and look up a ticket by its id. When Ticketing does not serve these reads yet, it SHALL say ticket consultation is not available yet.
Implements: FR-TKT-10, FR-ACC-04, NFR-SEC-01, NFR-DAT-03, NFR-AVL-03

#### Scenario: Staff search tickets of a type in a period

- **WHEN** staff search the tickets of one type purchased from `2026-12-01` to `2026-12-07`
- **THEN** Ticketing receives the type, `from` as Lisbon midnight of `2026-12-01` and `until` as Lisbon midnight of `2026-12-08`, both in UTC, and the screen lists each ticket with its owner, state, journeys left and validity

#### Scenario: Staff look up a ticket

- **WHEN** staff look up a ticket by its id
- **THEN** the screen shows that ticket, and a `404 NOT_FOUND` says no ticket has that id

#### Scenario: Ticket consultation is not served yet

- **WHEN** Ticketing answers the ticket search with `404` without the contract's error envelope
- **THEN** the screen says ticket consultation is not available yet and offers no lookup

#### Scenario: Ticketing rejects the role

- **WHEN** Ticketing answers the ticket search with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required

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

### Requirement: Incomplete purchases have a definitive manual outcome

Ticketing SHALL let authorised deployment operators cancel incomplete purchases after verifying that no ticket was issued and no payment was taken. It SHALL retain the original purchase and key, record the cancellation once, and replay the recorded outcome for the same authenticated account, key and type.
Implements: FR-TKT-05, NFR-COM-06, NFR-REL-01

#### Scenario: An existing intent needs reconciliation
- **WHEN** a passenger retries a pending purchase or a completed purchase without a ticket which has no recorded cancellation
- **THEN** Ticketing returns 503 `PURCHASE_RECONCILIATION_REQUIRED` without simulating payment or issuing a ticket.

#### Scenario: Verified cancellation
- **WHEN** an authorised operator confirms that no payment was taken and the incomplete purchase has no ticket
- **THEN** Ticketing records one cancellation with its time and operational reference and retains the original purchase and key.
- **AND** repeated or concurrent cancellation requests cannot replace the original record.
- **AND** retrying the same account, key and type returns 422 `PURCHASE_CANCELLED` without simulating payment or issuing a ticket.

#### Scenario: Cancellation would be unsafe
- **WHEN** the purchase is missing, a ticket exists, payment clearance is absent, or the purchase already has a committed decline
- **THEN** the operator action changes nothing.

#### Scenario: Account and operator boundaries
- **WHEN** a different passenger submits the same purchase key
- **THEN** they receive only the outcome of their own intent.
- **WHEN** a passenger or ordinary staff caller attempts to invoke reconciliation over HTTP
- **THEN** no reconciliation operation is available to them.

#### Scenario: Database unavailable during reconciliation
- **WHEN** the reconciliation transaction cannot commit
- **THEN** any prior state stays intact and the operator can safely retry.

### Requirement: Web distinguishes manual reconciliation from a temporary failure

Web SHALL keep the pending intent when Ticketing indicates reconciliation is needed and distinguish that case from a transient failure. It SHALL clear the saved intent once the same purchase returns a definitive cancellation.
Implements: FR-TKT-05, NFR-COM-06

#### Scenario: Operator review required
- **WHEN** a purchase answers 503 `PURCHASE_RECONCILIATION_REQUIRED`
- **THEN** Web explains that the outcome needs review and offers a manual retry with the same account, key and type.
- **AND** other purchases stay blocked until a definitive outcome.

#### Scenario: Original intent cancelled
- **WHEN** retrying the original intent answers 422 `PURCHASE_CANCELLED`
- **THEN** Web displays the cancellation, clears the saved intent and allows a new purchase with a fresh key.

#### Scenario: Temporary failure while waiting
- **WHEN** a retry gets a generic dependency error or times out
- **THEN** the intent stays saved and no automatic retry or new purchase occurs.

### Requirement: Buy tickets and My tickets tabs

The web application SHALL show the tickets screen as two tabs, Buy tickets at `/tickets` with the ticket types and My tickets at `/tickets/mine` with the passenger's own tickets and boarding, marking the open tab as the current page.
Implements: FR-TKT-02, FR-TKT-06, NFR-USA-01

#### Scenario: Passenger switches to My tickets

- **WHEN** a signed-in passenger on Buy tickets selects My tickets
- **THEN** the address becomes `/tickets/mine`, My tickets is marked as the current page, and their tickets are listed without the ticket types

#### Scenario: Visitor or staff opens My tickets

- **WHEN** a visitor or a staff member opens `/tickets/mine`
- **THEN** the visitor reads "Sign in with a passenger account to see your tickets.", whose "Sign in" is the link to the sign-in screen and the sentence's only link, staff are told only passenger accounts have tickets, and no ticket list is read
