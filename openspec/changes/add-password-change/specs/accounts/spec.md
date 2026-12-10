## ADDED Requirements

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
