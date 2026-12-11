## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Buy tickets and My tickets tabs

The web application SHALL show the tickets screen as two tabs, Buy tickets at `/tickets` with the ticket types and My tickets at `/tickets/mine` with the passenger's own tickets and boarding, marking the open tab as the current page.
Implements: FR-TKT-02, FR-TKT-06, NFR-USA-01

#### Scenario: Passenger switches to My tickets

- **WHEN** a signed-in passenger on Buy tickets selects My tickets
- **THEN** the address becomes `/tickets/mine`, My tickets is marked as the current page, and their tickets are listed without the ticket types

#### Scenario: Visitor or staff opens My tickets

- **WHEN** a visitor or a staff member opens `/tickets/mine`
- **THEN** the visitor reads "Sign in with a passenger account to see your tickets.", whose "Sign in" is the link to the sign-in screen and the sentence's only link, staff are told only passenger accounts have tickets, and no ticket list is read
