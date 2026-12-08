## ADDED Requirements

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
- **THEN** no purchase can start: the visitor is asked to sign in and staff are told that buying needs a passenger account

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
