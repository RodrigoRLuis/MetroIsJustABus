# accounts Specification

## Purpose

Enables passengers to register, sign in and sign out, manage their profile, and delete their account in the web application while restricting staff views to authenticated staff users.

## Requirements

### Requirement: Passenger account registration
The web application SHALL provide a passenger sign-up form that submits `email`, `password` (minimum 12 characters), and `display_name` to Core `POST /api/v1/accounts` and handles duplicate-email or validation errors cleanly. All account screen text SHALL come from the `en`/`pt` translation files and the forms SHALL be usable on phone-width screens.
Implements: FR-ACC-01, NFR-USA-01, NFR-USA-04

#### Scenario: Passenger registers a new account
- **WHEN** an unauthenticated user submits valid `email`, `password`, and `display_name` on the sign-up form
- **THEN** the client sends `POST /api/v1/accounts` and displays a confirmation prompting the user to sign in

#### Scenario: Registration fails with duplicate email
- **WHEN** Core returns `409` with `error.code` `EMAIL_ALREADY_REGISTERED`
- **THEN** the sign-up form displays a translated duplicate-email error with the correlation ID

### Requirement: User authentication and session management
The web application SHALL allow passengers and staff to sign in via Core `POST /api/v1/sessions`, store the issued JWT in `sessionStorage`, attach `Authorization: Bearer <token>` on authenticated requests, and clear the session on sign-out. Every Core account call SHALL use a timeout, and only `GET` calls SHALL be retried.
Implements: FR-ACC-02, NFR-COM-04, NFR-COM-05, NFR-COM-06

#### Scenario: User signs in and signs out
- **WHEN** a user submits valid credentials on the sign-in form
- **THEN** the client stores the returned `access_token` in `sessionStorage`, loads the user profile via `GET /api/v1/accounts/me` with the bearer header, and clears the token when the user clicks sign-out

#### Scenario: Sign-in fails with invalid credentials or Core unavailable
- **WHEN** Core returns `401` (`INVALID_CREDENTIALS`) or `503` (`DEPENDENCY_UNAVAILABLE`)
- **THEN** no token is stored and a translated error message with `correlation_id` is displayed

### Requirement: Authenticated profile viewing and editing
The web application SHALL display the authenticated user's `email`, `display_name`, `role`, and `created_at` (formatted in the `Europe/Lisbon` time zone) from `GET /api/v1/accounts/me` and allow updating `display_name` via `PATCH /api/v1/accounts/me`. When the profile cannot be loaded, the page SHALL stay usable instead of rendering empty.
Implements: FR-ACC-03, NFR-AVL-03

#### Scenario: Authenticated user updates profile display name
- **WHEN** a signed-in user submits a new `display_name` on the profile form
- **THEN** the client sends `PATCH /api/v1/accounts/me` with the bearer token and updates the displayed profile

#### Scenario: Expired or missing token clears session on profile request
- **WHEN** `GET` or `PATCH /api/v1/accounts/me` returns `401` (`AUTHENTICATION_REQUIRED`)
- **THEN** the stored token is cleared and the user is returned to the sign-in view with an authentication-required notice

#### Scenario: Profile load fails because Core is unavailable
- **WHEN** `GET /api/v1/accounts/me` fails with `503` (`DEPENDENCY_UNAVAILABLE`) or `REQUEST_TIMEOUT` after its retry
- **THEN** the stored token is kept, the page shows a translated error with the `correlation_id`, a retry action that repeats the request, and the sign-out action

### Requirement: Account deletion
The web application SHALL allow an authenticated passenger to delete their account via `DELETE /api/v1/accounts/me` after explicit confirmation, clearing the local session upon `204` success.
Implements: FR-ACC-05

#### Scenario: Passenger confirms account deletion
- **WHEN** an authenticated user confirms account deletion
- **THEN** the client sends `DELETE /api/v1/accounts/me` with the bearer token, clears `sessionStorage`, and returns to the unauthenticated state

#### Scenario: Account deletion with an expired or missing token
- **WHEN** `DELETE /api/v1/accounts/me` returns `401` (`AUTHENTICATION_REQUIRED`)
- **THEN** the stored token is cleared and the user is returned to the sign-in view with an authentication-required notice

#### Scenario: Account deletion fails because Core is unavailable
- **WHEN** `DELETE /api/v1/accounts/me` fails with `503` (`DEPENDENCY_UNAVAILABLE`) or `REQUEST_TIMEOUT`
- **THEN** the request is not retried, the session and profile are kept, and a translated error with the `correlation_id` is displayed

### Requirement: Staff area role gating
The web application SHALL show the staff navigation link and render staff operations only when the authenticated session carries `role: "staff"`.
Implements: FR-ACC-04

#### Scenario: Unauthenticated user or passenger accesses staff route
- **WHEN** an unauthenticated user or a user with `role: "passenger"` navigates to `/staff`
- **THEN** the `Staff` navigation link is not shown and `/staff` renders an access-restricted notice instead of staff operations

#### Scenario: Authenticated staff user accesses staff route
- **WHEN** a user signed in with a JWT claiming `role: "staff"` navigates to `/staff`
- **THEN** the `Staff` navigation link is visible and `/staff` renders the staff operations view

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

### Requirement: Accounts change their password in the web application

The web application SHALL let a signed-in passenger or staff member change their password on the Account screen, SHALL check the new password's rules before sending, SHALL send the change once, and SHALL clear the password fields after every answer, except that a wrong current password clears only the current password field.
Implements: FR-ACC-03, FR-ACC-02, NFR-SEC-01, NFR-SEC-08, NFR-COM-05, NFR-COM-06, NFR-USA-03, NFR-USA-04

#### Scenario: Passenger changes their password
- **WHEN** a signed-in passenger types their current password, a new password of 12 or more characters and the same confirmation, and submits
- **THEN** core receives `POST /api/v1/accounts/me/password` with `current_password` and `new_password` and the passenger's token
- **AND** on `204` the screen confirms the change and the three fields are empty

#### Scenario: Staff changes their password
- **WHEN** a signed-in staff member submits a valid change
- **THEN** the same request is sent with the staff token and the change is confirmed

#### Scenario: Rules checked before sending
- **WHEN** the new password has fewer than 12 or more than 200 characters, the confirmation differs from it, or it equals the current password
- **THEN** the screen names the broken rule, nothing is sent, and the fields are kept

#### Scenario: Wrong current password or unchanged password
- **WHEN** core answers `422 CURRENT_PASSWORD_INCORRECT` or `422 PASSWORD_UNCHANGED`
- **THEN** the screen says which one, with the correlation id, and the session stays
- **AND** after `CURRENT_PASSWORD_INCORRECT` only the current password field is empty and the new password and its confirmation are kept, and after `PASSWORD_UNCHANGED` the three fields are empty

#### Scenario: Core unavailable or no answer
- **WHEN** core answers `503`, the proxy answers `502` or `504` because core crashed or did not answer, or the request times out after 1 s or fails on the network
- **THEN** the screen says the change could not be confirmed and may have gone through, and that a refused current password then means the new one is in use
- **AND** nothing is resent automatically, and the three fields are empty

#### Scenario: Session no longer valid
- **WHEN** core answers `401 AUTHENTICATION_REQUIRED`
- **THEN** the session ends, the screen asks the person to sign in again, and no password stays on screen

#### Scenario: Not signed in
- **WHEN** no one is signed in
- **THEN** the Account screen shows no Change password section

#### Scenario: Portuguese
- **WHEN** the language is Portuguese
- **THEN** the section's labels, rule messages and answers are in Portuguese

### Requirement: Own password change

Core SHALL let a signed-in passenger or staff account replace its own password with
`POST /api/v1/accounts/me/password`. The new password SHALL be accepted only when the request's current password
matches and differs from it. Core SHALL store only the hash of the new password, never return or log either password, and change no
other account. Tokens issued before the change SHALL stay valid until they expire.

Implements: FR-ACC-03, FR-ACC-02, NFR-SEC-01, NFR-SEC-06, NFR-SEC-08

#### Scenario: Passenger changes their password

- **GIVEN** passenger `Ana` is signed in with password `old-password-1`
- **WHEN** she sends `POST /api/v1/accounts/me/password` with `current_password` `old-password-1` and
  `new_password` `new-password-22`
- **THEN** core answers `204` with an empty body
- **AND** `POST /api/v1/sessions` with `new-password-22` answers `200`
- **AND** `POST /api/v1/sessions` with `old-password-1` answers `401` with error code `INVALID_CREDENTIALS`
- **AND** no other account's password hash changed.

#### Scenario: Staff changes their password

- **WHEN** a staff account sends a valid password change
- **THEN** core answers `204` and the staff account signs in with the new password and receives role `staff`.

#### Scenario: Wrong current password

- **WHEN** a signed-in account sends a password change whose `current_password` is wrong, whether it is an
  empty-looking value, a near miss or another account's password
- **THEN** core answers `422` with error code `CURRENT_PASSWORD_INCORRECT` and the same message for every wrong
  value
- **AND** the stored password hash is unchanged and the old password still signs in.

#### Scenario: New password equal to the current one

- **WHEN** a signed-in account sends a password change whose `current_password` is correct and whose
  `new_password` is the same value
- **THEN** core answers `422` with error code `PASSWORD_UNCHANGED`
- **AND** the stored password hash is unchanged and the password still signs in
- **AND** the same request with a wrong `current_password` answers `422` with error code
  `CURRENT_PASSWORD_INCORRECT`, even when `new_password` equals it.

#### Scenario: New password breaks the rules or the body is invalid

- **WHEN** a password change has a `new_password` of 11 or 201 characters, a missing `current_password`, a
  non-string value, an empty body, or an extra field such as `email`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** the stored password hash is unchanged.

#### Scenario: Missing or invalid token

- **WHEN** a password change is sent without an `Authorization` header, or with an expired or forged token
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`
- **AND** no password check or database write runs.

#### Scenario: Token of a deleted account

- **GIVEN** a passenger deleted their account while holding an unexpired token
- **WHEN** that token is sent with a password change
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`
- **AND** the anonymised account still has no password hash.

#### Scenario: Earlier tokens stay valid until they expire

- **GIVEN** a passenger holds a token issued before changing their password
- **WHEN** they send `GET /api/v1/accounts/me` with that token 60 seconds after the change
- **THEN** core answers `200`
- **AND** the same request 1801 seconds after the token's `iat` answers `401` with error code
  `AUTHENTICATION_REQUIRED`.

#### Scenario: Concurrent password changes

- **WHEN** two password changes for the same account, both with the correct current password and different new
  passwords, run at the same time
- **THEN** exactly one answers `204` and the other answers `422` with error code `CURRENT_PASSWORD_INCORRECT`
- **AND** exactly the new password of the request that answered `204` signs in.

#### Scenario: Repeated request after a success

- **WHEN** a client repeats a password change that already answered `204`, with the same body
- **THEN** core answers `422` with error code `CURRENT_PASSWORD_INCORRECT`
- **AND** the password set by the first request still signs in.

#### Scenario: Database down during a password change

- **WHEN** core's database is unreachable when an account changes its password, or the connection drops in the
  middle of the change, before or after the hash update but before it is committed
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** once the database is back, the old password still signs in and the new one does not.

#### Scenario: Passwords never in logs or responses

- **WHEN** an account changes its password, then fails one change with a wrong current password
- **THEN** none of the captured log lines and none of the response bodies contains either password, the old
  hash or the new hash.

### Requirement: Staff accounts screen in the web application

The web application SHALL let a signed-in staff member list the active staff accounts and create a staff account from an email, a display name and an initial password, checked against core's rules before sending. It SHALL keep the input when a creation fails and SHALL never show the password again after sending.

Implements: FR-ACC-04, FR-ACC-02, NFR-SEC-01, NFR-SEC-06, NFR-COM-05, NFR-COM-06, NFR-USA-04

#### Scenario: Staff see who has staff access

- **GIVEN** staff are signed in
- **WHEN** they open **Staff accounts** from the staff menu
- **THEN** the web app sends `GET /api/v1/admin/accounts?role=staff` with the staff token
- **AND** lists each account's email, display name and creation date in Lisbon time, in core's order.

#### Scenario: Staff create a staff account

- **GIVEN** staff fill in `rui@example.org`, `Rui` and the same 12-character password twice
- **WHEN** they press **Create staff account**
- **THEN** the web app sends `POST /api/v1/admin/accounts` once, with the staff token and only the email, password and display name
- **AND** on `201` it confirms the creation for `rui@example.org`, clears the form, reloads the list and says to share the password privately and change it on the Account screen
- **AND** the password appears nowhere on the screen.

#### Scenario: Input broken before sending

- **WHEN** the email has no `@` or no dot in its domain, the display name is blank, the password has 11 characters, or the two passwords differ
- **THEN** the web app sends no request, names the broken rule in a translated message and keeps the input.

#### Scenario: Email already registered

- **WHEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`, for a passenger's or a staff member's email
- **THEN** the web app says in a translated message that the email already has an account
- **AND** keeps the input and does not resend.

#### Scenario: Core down or no answer during creation

- **WHEN** the creation answers `503`, or gets no answer within 10 seconds
- **THEN** the web app says the creation may have happened, reloads the list, keeps the input and offers **Send again**
- **AND** sending again creates at most one account, because core answers a taken email with `409 EMAIL_ALREADY_REGISTERED`.

#### Scenario: Send again finds the account already created

- **GIVEN** a creation answered `503` after core had committed it
- **WHEN** staff press **Send again** and core answers `409 EMAIL_ALREADY_REGISTERED`
- **THEN** the web app reloads the list and says that the earlier attempt created the account if its email is listed, rather than asking for another email
- **AND** keeps the input and does not offer **Send again**.

#### Scenario: Core down while listing

- **WHEN** the list answers `503`
- **THEN** the web app shows a translated message with the correlation id and a retry, and the creation form stays usable.

#### Scenario: Passenger, visitor or ended session

- **WHEN** a passenger or a visitor opens `/staff/accounts`
- **THEN** the web app shows the access notice, shows no **Staff accounts** entry and sends no request to `/api/v1/admin/accounts`
- **AND** when core answers a staff request with `401` the session ends, and with `403` the access notice replaces the screen.
