## Context

Core owns accounts (`core/accounts/`). The code is layered: the handler validates the body and the token, the
service holds the rules, and the repository holds the SQL. Passwords are hashed with argon2id (`passwords.py`,
TD-001 of add-accounts-and-authentication), and `verify_password` always runs one full check. Tokens are RS256
and last 30 minutes. Ticketing and notification verify them locally, and ADR-005 records that a token cannot be
revoked before it expires. Core rejects the token of a deleted account because `find_active` filters on
`deleted_at IS NULL`, and `AccountGone` maps to `401 AUTHENTICATION_REQUIRED`. Login rate limiting (#92) does
not exist yet.

## Goals / Non-Goals

**Goals:**

- One synchronous endpoint on core, with no new table, column, event or component.
- The password check and the hash swap are safe under concurrent requests (invariants 3 and 5, and the
  optimistic-locking convention).

**Non-Goals:**

- Revoking tokens issued before the change. ADR-005 says tokens cannot be revoked, and this change does not
  reopen that decision.
- Throttling wrong attempts. That is #92. Each wrong attempt already costs one argon2id check, the same as a
  failed login.
- Password reset for a forgotten password. That needs email delivery, and ADR-007 makes delivery in-app only.
- An audit entry. FR-HIS-03 and the `history-audit` spec cover staff changes to operational entities, and
  `PATCH /accounts/me` by staff is not audited either.

## Decisions

### TD-001: `POST /api/v1/accounts/me/password`, answering `204`

Serves FR-ACC-03 and FR-ACC-02. The endpoint is a sub-resource of the own account, with `current_password` and
`new_password` in the body (schema `PasswordChange`, `additionalProperties: false`). It is guarded by
`require_auth()` without a role, so passengers and staff can both use it. The validation reuses the handler's
`body()` and `text()`: `new_password` is 12 to 200 characters, the same as registration, and `current_password`
is 1 to 200, the same as login.

A `new_password` equal to the current password changes nothing and answers `422 PASSWORD_UNCHANGED`, a new error
code asked for in the review of PR #167. A silent `204` would let a user believe they had replaced a password
that is still the old one. The service checks this after `current_password` is verified. A verified
`current_password` is the stored password, so a plain comparison of the two request fields is enough: no second
argon2id run is needed, and the new password is not hashed. A wrong `current_password` therefore still answers
`CURRENT_PASSWORD_INCORRECT` first, whatever `new_password` is. The status is `422`, not `400`, because the body
is valid on its own and the rule depends on the stored password.

Alternatives:
- Accept a new password equal to the current one and answer `204`. Rejected in the review of PR #167: the
  request then does nothing while reporting success.
- Compare the two fields before verifying `current_password`. Rejected: which error a caller gets would then
  depend on input the caller has not proved, and the rule is about the stored password, not about two strings.
- Accept `password` in `PATCH /accounts/me`. Rejected: that operation is a partial update of profile fields, and
  it would need `current_password` as a field that is not part of the profile. It would also break the existing
  scenario that `PATCH` rejects `password` with `400`.
- `PUT /accounts/me/password`. Rejected: `PUT` suggests idempotency, and this request is not idempotent, because
  after a success the same body fails the current-password check. `POST` matches what actually happens.

### TD-002: a wrong current password answers `422 CURRENT_PASSWORD_INCORRECT`

Serves FR-ACC-02 and NFR-SEC-08. The token is valid, so the request is authenticated and `401` is wrong. A `401`
would also hit the web client's rule of clearing the session on `401`, and sign the user out for a typo. A wrong
current password breaks a business rule, which is `422` under the project's status code convention. Every wrong
value gets the same message.

Alternatives:
- `422 INVALID_CREDENTIALS`, as the issue suggests. Rejected: that code already means "email or password is
  wrong" with status `401` on login. Using it with a second status and a different meaning would make clients
  branch on the status as well as the code.
- `403 FORBIDDEN`. Rejected: that code means the role is wrong, and the web client treats it that way.

### TD-003: compare-and-set on the stored hash

Serves NFR-SEC-06 and invariant 5. The service reads the active account's hash with a new
`find_password_hash(account_id)`. It verifies `current_password` against that hash and hashes `new_password`.
Then the repository runs
`UPDATE accounts SET password_hash = %s WHERE id = %s AND password_hash = %s AND deleted_at IS NULL`, and the
service checks the row count. If no row was updated, another change won the race, so the service answers
`CURRENT_PASSWORD_INCORRECT`: the current password the caller sent is no longer the stored one. If the account
is missing or deleted at the read, the service raises `AccountGone`, which maps to `401`.

The argon2 checks run outside the row lock. So two concurrent changes never wait about 100 ms for each other's
hashing, and exactly one of them wins. Every operation in the request touches only one table, so the request
needs only its single connection transaction (invariant 3).

Alternatives:
- `SELECT ... FOR UPDATE`, then verify and update while holding the lock. Rejected: the lock would be held for
  two argon2id runs, and the compare-and-set gives the same result with one ordinary statement.
- An unguarded read, verify and write. Rejected: two concurrent requests would both answer `204` while only the
  last write takes effect. That is a read-modify-write the project conventions forbid.

### TD-004: no Idempotency-Key, and repeating a success answers `422`

Serves invariant 5. Repeating the request never issues, consumes or delivers anything twice. The worst case is
that a client whose `204` was lost sees `422` on its retry, and the new password works anyway. The web client
retries only `GET` calls, so it does not resend this request.

Alternative: treat a repeat as a success when `new_password` matches the stored hash. Rejected: it costs a second
argon2id check on every wrong attempt, and it gives anyone holding the token a second password guess per
request.

### TD-005: earlier tokens stay valid until they expire

Serves FR-ACC-02, under ADR-005. Tokens are verified locally in three components and carry no password version.
Rejecting earlier tokens would need a new claim, a lookup in every backend, or a denylist. Each of those is a
cross-component change that needs its own ADR. The 30-minute lifetime bounds the exposure. The contract's
description of the operation says this, so #159 can tell the user. Issue #74 is about tokens of deleted accounts
in ticketing and notification, so it does not affect this decision.

Alternative: put a `pwd_changed_at` check in core only. Rejected: it would protect only core, while the same
token still worked against ticketing and notification. That gives a false sense of revocation.

### TD-006: logging

Serves NFR-SEC-06. The handler logs `Password changed account_id=<id>` on success and
`Password change refused account_id=<id>` on a wrong current password or an unchanged password. It logs no field
of the body. The new `CurrentPasswordIncorrect` and `PasswordUnchanged` exceptions in `model.py` carry no data.

## Cross-component interactions

None. The endpoint is called by the web client (web → core over REST, an allowed path) in #159, synchronously,
because the user waits for the result (NFR-COM-04). The contract is `contracts/openapi/core-v1.yaml`. Core's
database calls follow the existing pattern: if the database is unreachable, core answers
`503 DEPENDENCY_UNAVAILABLE` through the application's error handler (NFR-COM-05). The read, the
compare-and-set and the commit share one transaction (`with connection:` in `core/database.py`), so a connection
that drops before the commit leaves the old hash in place. An integration test shows this by ending the
request's own database connection before and after the compare-and-set. Duplicates are covered by
TD-004 (NFR-COM-06). No operation spans more than one component (NFR-COM-07).

## Data

The data is the existing `accounts.password_hash`, owned by core. There is no migration, so the change is
compatible with the previous release. The old hash is overwritten and not kept. A password hash is a credential,
not history, so invariant 9 does not apply to it. Retention (NFR-DAT-01) is unchanged: account deletion clears
the hash.

## Risks / Trade-offs

- [A stolen token allows unlimited current-password guesses until #92 lands] → Each guess costs one argon2id run,
  and the token expires within 30 minutes. Record on #92 that this endpoint should share the login limiter.
- [A stolen token plus the known password lets an attacker lock out the owner] → The attacker could also just
  log in with the password. This endpoint adds no new capability.
- [Earlier tokens outlive the change by up to 30 minutes] → Documented in the contract. Revocation needs an ADR
  of its own (TD-005).
- [Each request runs two argon2id operations (verify, then hash), about 64 MiB each, one after the other] → The
  cost is the same as a registration plus a login, so this endpoint adds no new kind of load. Core runs on
  Flask's built-in server (`app.run`), which bounds concurrency only by threads. That is true for registration
  and login already, and the change does not alter it.

## Migration Plan

Deploy core as usual. No schema change. Rollback means redeploying the previous core image: the endpoint
disappears, and hashes written by it stay valid argon2id hashes that the old login code verifies.
