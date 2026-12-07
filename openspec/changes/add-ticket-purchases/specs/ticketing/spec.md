## ADDED Requirements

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
