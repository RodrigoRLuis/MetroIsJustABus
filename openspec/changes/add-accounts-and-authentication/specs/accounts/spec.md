# Spec Delta

## ADDED Requirements

### Requirement: Passenger registration

Core SHALL create an account with role `passenger` from an email, a password of at least 12 characters and a
display name. Emails SHALL be unique regardless of case. Registration SHALL never create a staff account.

Implements: FR-ACC-01, NFR-SEC-06, NFR-SEC-08

#### Scenario: Passenger registers

- **WHEN** a client sends `POST /api/v1/accounts` with email `ana@example.org`, a 12-character password and
  display name `Ana`
- **THEN** core answers `201` with the account id, email, display name, role `passenger` and creation instant
- **AND** the response contains no password or password hash.

#### Scenario: Email already registered

- **WHEN** a client registers `Ana@Example.org` while an account with `ana@example.org` exists
- **THEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** no account is created.

#### Scenario: Concurrent registrations of the same email

- **WHEN** two registrations with the same email arrive at the same time
- **THEN** exactly one answers `201` and the other answers `409` with error code `EMAIL_ALREADY_REGISTERED`
- **AND** exactly one account with that email exists.

#### Scenario: Invalid registration or an attempt to choose the role

- **WHEN** a registration has an 11-character password, an invalid email, or an extra field such as
  `role: staff`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no account is created.

#### Scenario: Database down during registration

- **WHEN** core's database is unreachable while a passenger registers
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE` within the consultation timeout budget
- **AND** no account exists afterwards.

### Requirement: Login issues an access token

Core SHALL answer valid credentials of an active account with an access token that follows the access token
contract, and SHALL answer every failed login with the same `401 INVALID_CREDENTIALS`, whether the email is
unknown or the password is wrong.

Implements: FR-ACC-02, NFR-SEC-01

#### Scenario: Valid credentials

- **WHEN** a registered passenger sends `POST /api/v1/sessions` with their email in any letter case and their
  password
- **THEN** core answers `200` with `token_type` `Bearer`, `expires_in` `1800` and an access token
- **AND** the token's claims validate against the token claims schema, with `sub` the account id and `role`
  `passenger`
- **AND** the token verifies with the public key configured for the other backends.

#### Scenario: Wrong password and unknown email look the same

- **WHEN** one login uses a registered email with a wrong password and another uses an unregistered email
- **THEN** both answer `401` with error code `INVALID_CREDENTIALS` and the same message.

#### Scenario: Database down during login

- **WHEN** core's database is unreachable during a login
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** issues no token.

### Requirement: Backends verify the access token

Each backend SHALL accept a request to an endpoint that requires an account only with a bearer token signed
with RS256 by core's key, with issuer `core`, audience `metroisjustabus`, an expiry in the future and a `sub` in
the lower-case hyphenated UUID form of the token contract. Otherwise it SHALL answer `401
AUTHENTICATION_REQUIRED` before any business logic runs.

Implements: NFR-SEC-01, FR-ACC-02

#### Scenario: Missing or malformed token

- **WHEN** a request to `GET /api/v1/accounts/me` has no `Authorization` header, or a header that is not a
  bearer JWT
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`
- **AND** no business logic or database write runs for the request.

#### Scenario: Expired token

- **WHEN** a token issued at `iat` is presented 1801 seconds later
- **THEN** the request is answered `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Forged or misdirected token

- **WHEN** a token is signed with a different RSA key, uses algorithm `none` or `HS256` (including HS256 keyed
  with core's public key), or has an issuer or audience other than `core` and `metroisjustabus`
- **THEN** the request is answered `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Subject not in the contract's form

- **WHEN** a token correctly signed by core's key has a `sub` that is a UUID in upper case, without hyphens, in
  braces or as `urn:uuid:`
- **THEN** the request is answered `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Expiry across a daylight-saving change and past midnight

- **WHEN** a token is issued at 00:45 UTC on 2026-10-25, the night Lisbon leaves summer time, or at 23:50 UTC
  on any day
- **THEN** it is accepted until exactly 1800 seconds after `iat` and rejected afterwards, independent of local
  time.

### Requirement: Staff role required for staff functionality

Each backend SHALL answer a request to a staff endpoint with `403 FORBIDDEN` when the verified token's role is
not `staff`, before any business logic runs.

Implements: FR-ACC-04, NFR-SEC-01

#### Scenario: Passenger calls a staff endpoint

- **WHEN** a valid passenger token is sent to an endpoint that requires role `staff`
- **THEN** the backend answers `403` with error code `FORBIDDEN`
- **AND** the endpoint's business logic does not run.

#### Scenario: Staff calls a staff endpoint

- **WHEN** a valid staff token is sent to an endpoint that requires role `staff`
- **THEN** the request reaches the endpoint's business logic with the token's account id and role.

#### Scenario: No token on a staff endpoint

- **WHEN** a request without a token is sent to an endpoint that requires role `staff`
- **THEN** the backend answers `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Role claim edited by the client

- **WHEN** a passenger token's payload is changed to role `staff` without re-signing
- **THEN** the backend answers `401` with error code `AUTHENTICATION_REQUIRED`.

### Requirement: Own profile

Core SHALL let an authenticated account read its own account and change its own display name, and SHALL only
ever act on the account identified by the token. The profile holds no notification contact data.

Implements: FR-ACC-03, NFR-SEC-06

#### Scenario: Read own account

- **WHEN** a passenger sends `GET /api/v1/accounts/me` with a valid token
- **THEN** core answers `200` with that account's id, email, display name, role and creation instant.

#### Scenario: Change display name

- **WHEN** a passenger sends `PATCH /api/v1/accounts/me` with display name `Ana Sousa`
- **THEN** core answers `200` with the updated account
- **AND** no other account changes.

#### Scenario: Fields that cannot be changed

- **WHEN** a `PATCH /api/v1/accounts/me` body is empty or contains `email`, `role` or `password`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** the account is unchanged.

#### Scenario: No token

- **WHEN** `GET` or `PATCH /api/v1/accounts/me` is sent without a valid token
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Token of a deleted account

- **WHEN** `GET` or `PATCH /api/v1/accounts/me` is sent with an unexpired token whose account has been deleted
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`.

### Requirement: Own account deletion

Core SHALL let a passenger delete their own account by clearing its email, password hash and display name and
recording the deletion instant, keeping the account id, and SHALL append exactly one `core.account.deleted`
event to the outbox in the same transaction.

Implements: FR-ACC-05, NFR-SEC-06, NFR-REL-02

#### Scenario: Passenger deletes their account

- **WHEN** a passenger sends `DELETE /api/v1/accounts/me` with a valid token
- **THEN** core answers `204`
- **AND** the account keeps its id, has no email, password hash or display name, and has a deletion instant
- **AND** the outbox holds one `core.account.deleted` event whose data validates against its schema and names
  that account id.

#### Scenario: Deleted account cannot log in and the email is free again

- **WHEN** the former credentials are sent to `POST /api/v1/sessions` after deletion
- **THEN** core answers `401` with error code `INVALID_CREDENTIALS`
- **AND** a new registration with the same email succeeds with a new account id.

#### Scenario: Repeated deletion

- **WHEN** a client retries `DELETE /api/v1/accounts/me` with the same token after the first one succeeded
- **THEN** core answers `204`
- **AND** the outbox still holds exactly one `core.account.deleted` event for that account.

#### Scenario: Concurrent deletions

- **WHEN** two deletion requests for the same account run at the same time
- **THEN** both answer `204` and the outbox holds exactly one `core.account.deleted` event for that account.

#### Scenario: Failure while deleting

- **WHEN** writing the outbox event fails during a deletion
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** the account still has its email, password hash and display name, and no event was appended.

#### Scenario: Staff cannot delete their account

- **WHEN** a staff token is sent to `DELETE /api/v1/accounts/me`
- **THEN** core answers `403` with error code `FORBIDDEN`
- **AND** the staff account is unchanged.

#### Scenario: Deletion without a token

- **WHEN** `DELETE /api/v1/accounts/me` is sent without a valid token
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`
- **AND** no account changes.

### Requirement: Passwords and tokens are protected

Core SHALL store passwords only as a salted, adaptive, memory-hard hash, and no component SHALL write a
password, password hash or access token to a log or to a response other than the login response.

Implements: NFR-SEC-06, NFR-SEC-02

#### Scenario: Stored password

- **WHEN** a passenger registers
- **THEN** the stored value is a hash that verifies against the password and differs from the hash stored for
  the same password on another account.

#### Scenario: Nothing secret in the logs

- **WHEN** a passenger registers, logs in, reads their profile with the token and fails a login
- **THEN** none of the captured log lines contains the password, a password hash or the token.

### Requirement: First staff account

Core SHALL provide a command that creates a staff account from an email and password supplied as secret
configuration, that changes nothing when a staff account with that email already exists, and that refuses a
password starting with `replace-with-`, the prefix of the `.env.example` placeholders.

Implements: FR-ACC-04, NFR-SEC-02

#### Scenario: Staff account created

- **WHEN** the command runs with an email that has no account
- **THEN** a staff account with that email exists and can log in, receiving a token with role `staff`.

#### Scenario: Command run again

- **WHEN** the command runs again with the same email
- **THEN** it succeeds and changes nothing.

#### Scenario: Email belongs to a passenger

- **WHEN** the command runs with the email of a passenger account
- **THEN** it fails with an error saying the email belongs to a non-staff account
- **AND** the passenger account keeps role `passenger`.

#### Scenario: Missing staff credentials

- **WHEN** the command runs without the staff email or password configured
- **THEN** it fails with an error naming the missing variable
- **AND** no account is created.

#### Scenario: Placeholder staff password

- **WHEN** the command runs with a password starting with `replace-with-`, such as the value in `.env.example`
- **THEN** it fails with exit code 2 and an error naming `STAFF_BOOTSTRAP_PASSWORD`, without printing its value
- **AND** no account is created.

### Requirement: Signing key is checked at startup

Core SHALL refuse to start when its token signing key is missing or is not a valid RSA private key, with an
error that names the configuration variable and never prints its value.

Implements: NFR-SEC-02, NFR-SEC-01

#### Scenario: Missing signing key

- **WHEN** core starts without `JWT_PRIVATE_KEY`
- **THEN** startup fails with an error naming `JWT_PRIVATE_KEY`.

#### Scenario: Placeholder signing key

- **WHEN** core starts with `JWT_PRIVATE_KEY` set to the placeholder from `.env.example`
- **THEN** startup fails with an error naming `JWT_PRIVATE_KEY`
- **AND** the error and logs do not contain the configured value.

#### Scenario: Valid signing key

- **WHEN** core starts with a valid RSA private key
- **THEN** it becomes healthy, and tokens it issues verify with the matching public key.
