## Why

`PATCH /api/v1/accounts/me` changes only `display_name`, and rejects `password`. So a password can never be changed
after it is set. A passenger who thinks their password has leaked cannot fix it. A staff account created by the
bootstrap command, or later by a colleague (#156), keeps a password that someone else chose. Issue #158 asks for
self-service password change on core. The web screen is a separate issue (#159).

Requirements: FR-ACC-03 (Must), FR-ACC-02 (Must), NFR-SEC-01 (Must), NFR-SEC-06 (Must), NFR-SEC-08 (Must)

## What Changes

- New endpoint `POST /api/v1/accounts/me/password` on core. It takes `current_password` and `new_password` and
  answers `204`. Any signed-in account can use it, passenger or staff, and it only changes the account named by
  the token.
- `new_password` follows the registration rule: 12 to 200 characters. A body with a missing or unknown field
  answers `400 VALIDATION_ERROR`.
- A wrong `current_password` changes nothing. Every wrong value gets the same answer: `422 CURRENT_PASSWORD_INCORRECT`.
  This is a new error code. It is not `401`, because the token is valid and a `401` would make the web client
  sign the user out.
- A `new_password` equal to the current password changes nothing and answers `422 PASSWORD_UNCHANGED`, also a
  new error code. A wrong `current_password` is still reported first.
- Core stores only the argon2id hash of the new password. The swap is a compare-and-set on the old hash, so of
  two concurrent changes only one succeeds.
- The passwords never appear in a log or a response.
- Access tokens issued before the change stay valid until they expire, which is at most 30 minutes. This is
  written down in the contract and in the design.
- An unexpired token whose account has been deleted answers `401 AUTHENTICATION_REQUIRED`, the same as every
  other `/accounts/me` operation.
- No event and no audit entry: no consumer needs one, and the audit trail records staff changes to operational
  entities (FR-HIS-03), not credentials.
- Not part of this change: rate limiting of wrong attempts (#92, still open), revoking earlier tokens, password
  reset by email, and the web screen (#159).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `accounts`: adds the requirement "Own password change". Existing requirements are unchanged, and `PATCH
  /api/v1/accounts/me` still rejects `password` with `400`.

## Impact

- **Owner**: core (FR-ACC). No other component changes. Ticketing and notification verify tokens locally and do
  not need to change, because earlier tokens stay valid.
- **Contracts**: `contracts/openapi/core-v1.yaml` gets the path `/api/v1/accounts/me/password` (operationId
  `changeOwnPassword`, `x-implemented: true`), a `PasswordChange` request schema, a 422 response with the codes
  `CURRENT_PASSWORD_INCORRECT` and `PASSWORD_UNCHANGED`, and a description of how earlier tokens behave. The change is
  additive, so no version bump.
- **Code**: `core/accounts/` (handler, service, repository, model exception). No migration: the existing
  `accounts.password_hash` column is enough.
- **Events**: none. **Migrations**: none. **Deployment configuration**: none.
- **Tests**: contract test in `tests/test_contracts.py`, unit tests in `core/tests/test_account_api.py`, and
  integration tests in `core/tests/integration/test_accounts.py` against real PostgreSQL.
- **Documentation**: the `accounts` main spec when archived. `features.md` needs no edit, because FEAT-CORE-02
  already covers FR-ACC-01 to FR-ACC-05. The web client (#159) uses the new contract later.
- **Requirements**: the issue cites NFR-SEC-02 for "no secrets in logs". requirements.md defines NFR-SEC-02 as
  secrets kept out of the repository. This change cites NFR-SEC-06 (password storage and personal data) instead,
  as the existing "Passwords and tokens are protected" requirement does. requirements.md is not edited.
