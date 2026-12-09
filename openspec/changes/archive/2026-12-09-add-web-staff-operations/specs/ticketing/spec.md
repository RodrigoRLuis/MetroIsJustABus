## ADDED Requirements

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
