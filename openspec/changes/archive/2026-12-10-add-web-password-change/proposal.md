# Proposal

## Why

Since #167 (`add-password-change`), core changes an account's password at `POST /api/v1/accounts/me/password`, for passengers and staff. Nothing in the web app calls it, so an account can change its password only with `curl`.

Issue #159 asks for a **Change password** form on the Account screen.

Requirements: FR-ACC-03 (Must), FR-ACC-02 (Must), NFR-SEC-01 (Must), NFR-SEC-08 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could)

## What Changes

- **The form.** The signed-in Account screen gets a **Change password** section, for passengers and staff, with three labelled fields: current password, new password and confirmation.
- **Rules before sending.** Web checks the rules of `PasswordChange` in `core-v1.yaml` before it sends anything:
  - the new password has 12 to 200 characters;
  - the confirmation matches it;
  - it differs from the current one.

  A broken rule is shown as a sentence, and nothing is sent.
- **The request.** Web sends the current and new password once, with the account's token and a 1 s timeout, like the other account changes. It never retries on its own, because a repeat after a change that went through is answered `422 CURRENT_PASSWORD_INCORRECT`.
- **The answer:**
  - **`204`:** the screen confirms the change and clears the fields;
  - **`422 CURRENT_PASSWORD_INCORRECT`:** the current password was wrong;
  - **`422 PASSWORD_UNCHANGED`:** the new password equals the current one;
  - **`400`:** the fields were refused;
  - **`503`, a timeout or a network failure:** the change may or may not have gone through. The screen says so, and says what a refused current password then means.

  After every answer the three fields are cleared, so no password stays on screen. The form stays, so the person can try again.
- **Session end.** A `401` ends the session, as on the other account actions.
- **Texts** in `en.ts` and `pt.ts`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `accounts`: adds changing the own password from the web application (FR-ACC-03).

## Impact

- **Owning component**: `web` owns the requirement added here: `web/src/pages/AccountPage.tsx`, `web/src/auth/AuthContext.tsx`, `web/src/api/coreAccounts.ts` and `web/src/i18n/`. Core decides and stores the password.
- **Contracts**: consumes `POST /api/v1/accounts/me/password` (`PasswordChange`, `204`, `400`, `401`, `422`, `503`) in `contracts/openapi/core-v1.yaml`. No contract change.
- **Other components**: none. No event, migration or new path.
- **Tests**: Vitest tests in `web/src/pages/AccountPage.test.tsx` and `web/src/api/coreAccounts.test.ts`.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
