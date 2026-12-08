## ADDED Requirements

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
