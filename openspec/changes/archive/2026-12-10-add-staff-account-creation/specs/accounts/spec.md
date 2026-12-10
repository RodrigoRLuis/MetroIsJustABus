## ADDED Requirements

### Requirement: Staff create staff accounts

Core SHALL let staff create an active account with role `staff` through `POST /api/v1/admin/accounts` from an
email, a password of at least 12 characters and a display name, validated as for passenger registration. Core
SHALL never change the role of an existing account, and SHALL never return or log the password or its hash.

Implements: FR-ACC-04, FR-ACC-02, NFR-SEC-01, NFR-SEC-06, NFR-SEC-08

#### Scenario: Staff create a staff account

- **GIVEN** staff account `A` is signed in
- **WHEN** `A` sends `POST /api/v1/admin/accounts` with email `rui@example.org`, a 12-character password and
  display name `Rui`
- **THEN** core answers `201` with the new account's id, email, display name, role `staff` and creation instant
- **AND** the response contains no password or password hash.

#### Scenario: The new staff account signs in

- **GIVEN** staff created the account `rui@example.org` with a password
- **WHEN** a client sends `POST /api/v1/sessions` with `RUI@example.org` and that password
- **THEN** core answers `200` with an access token whose `role` is `staff` and whose `sub` is the new account id
- **AND** that token is accepted by a staff endpoint.

#### Scenario: Email of a passenger

- **GIVEN** a passenger account with email `ana@example.org`
- **WHEN** staff send `POST /api/v1/admin/accounts` with email `Ana@Example.org`
- **THEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** the passenger account keeps role `passenger`, its password hash and its display name
- **AND** no account is created.

#### Scenario: Email of a staff account

- **WHEN** staff send `POST /api/v1/admin/accounts` with the email of an existing staff account
- **THEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** that account is unchanged and no account is created.

#### Scenario: Retry after a lost response

- **GIVEN** a creation of `rui@example.org` succeeded but its response never reached the client
- **WHEN** the client sends the same request again
- **THEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** exactly one account with that email exists.

#### Scenario: Concurrent creations of the same email

- **WHEN** two creations of the same email, or a creation and a passenger registration of the same email, arrive at
  the same time
- **THEN** exactly one answers `201` and the other answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** exactly one account with that email exists.

#### Scenario: Invalid body or an attempt to choose the role

- **WHEN** staff send a body with an 11-character password, an invalid email, an empty display name, a missing
  field, or an extra field such as `role`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no account is created.

#### Scenario: Passenger or anonymous caller

- **WHEN** `POST /api/v1/admin/accounts` is sent with a passenger token, or without a valid token
- **THEN** core answers `403` with error code `FORBIDDEN` for the passenger and `401` with error code
  `AUTHENTICATION_REQUIRED` without a token
- **AND** no account is created.

#### Scenario: Database down during creation

- **WHEN** core's database is unreachable while staff create an account
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no account exists afterwards.

#### Scenario: Nothing secret in the logs

- **WHEN** staff create an account
- **THEN** none of the captured log lines contains the password, the password hash, the token, the new email or the
  new display name
- **AND** the log line of the creation names the new account id and the acting staff account id.

### Requirement: Staff list staff accounts

Core SHALL serve `GET /api/v1/admin/accounts` to staff only, with a required `role` filter that accepts only
`staff`. It SHALL answer with every active staff account, holding id, email, display name, role and creation
instant, ordered by creation instant and then id, and SHALL never list passengers or deleted accounts.

Implements: FR-ACC-04, NFR-SEC-01, NFR-SEC-06

#### Scenario: Staff list who has staff access

- **GIVEN** the bootstrap staff account `A`, a staff account `B` created later by `A`, and passenger `P`
- **WHEN** staff send `GET /api/v1/admin/accounts?role=staff`
- **THEN** core answers `200` with `items` holding `A` then `B`, each with id, email, display name, role `staff`
  and creation instant
- **AND** `P` is not listed and no item holds a password hash.

#### Scenario: Missing or other role filter

- **WHEN** staff send `GET /api/v1/admin/accounts` without `role`, or with `role=passenger` or any other value
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Passenger or anonymous caller lists accounts

- **WHEN** `GET /api/v1/admin/accounts?role=staff` is sent with a passenger token, or without a valid token
- **THEN** core answers `403` with error code `FORBIDDEN` for the passenger and `401` with error code
  `AUTHENTICATION_REQUIRED` without a token.

#### Scenario: Database down during the list

- **WHEN** core's database is unreachable while staff list staff accounts
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`.
