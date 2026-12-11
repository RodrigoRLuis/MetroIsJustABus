# Design: Change Password in the Web Application

## Context

Core changes the password of the account named by the token at `POST /api/v1/accounts/me/password` (`add-password-change`, #167). The body is `{current_password, new_password}`:

- `current_password` follows the sign-in bounds, 1 to 200 characters;
- `new_password` follows the registration bounds, 12 to 200 characters.

The answers are:

- **`204`** with no body: the password changed;
- **`422 CURRENT_PASSWORD_INCORRECT`**, the same for every wrong value, or **`422 PASSWORD_UNCHANGED`** when the new password equals the current one, with nothing changed. A wrong current password is reported first;
- **`400 VALIDATION_ERROR`** for a malformed body;
- **`401 AUTHENTICATION_REQUIRED`** for a missing, expired or deleted account's token;
- **`503 DEPENDENCY_UNAVAILABLE`** when core's database is down.

The request is not idempotent: repeating it after a `204` answers `422 CURRENT_PASSWORD_INCORRECT`, because the current password has changed. Tokens issued before the change stay valid until they expire.

The Account screen (`add-web-accounts-auth`) already edits the display name and deletes the account through `AuthContext`, which ends the session on `401`. Account changes use a 1 s timeout and are sent once.

## Goals / Non-Goals

**Goals**

- A signed-in passenger or staff member changes their password and is told it worked (FR-ACC-03, FR-ACC-02).
- Broken rules are caught before anything is sent (NFR-SEC-08).
- No password stays on screen or in storage after an answer, and no retry is sent behind the person's back (NFR-COM-05, NFR-COM-06).

**Non-Goals**

- Resetting a forgotten password. Core has no reset endpoint.
- Password strength meters or rules beyond the contract's.
- Signing out other sessions. Core does not revoke tokens (ADR-005).

## Decisions

### TD-001: A Change password section on the Account screen, with the rules checked before sending

Implements: FR-ACC-03, FR-ACC-02, NFR-SEC-08, NFR-USA-03

The signed-in Account screen gets a **Change password** section after the profile form, for passengers and staff alike. It has three labelled password fields:

- **Current password**, `autocomplete="current-password"`;
- **New password**, `autocomplete="new-password"`, with the 12-character hint;
- **Confirm new password**, `autocomplete="new-password"`.

On submit, web checks these rules in this order and stops at the first one broken:

1. the new password has 12 to 200 characters;
2. the confirmation equals the new password;
3. the new password differs from the current one.

A broken rule shows one sentence as an alert, sends nothing and keeps the fields, so the person can fix the one that is wrong. The empty current password is left to the field's `required`, as on the sign-in form.

Alternatives:

- **A separate page, such as `/account/password`.** Rejected. Issue #159 asks for the form on the Account screen, and the screen already holds the other account actions.
- **Only the browser's constraint validation (`minLength`, `required`).** Rejected as the only check. It cannot compare two fields, its messages are not in the app's translation files, and the issue asks for the rules to be checked before sending. The attributes stay as a first hint.
- **Leave "differs from the current one" to core's `PASSWORD_UNCHANGED`.** Rejected as the only check. The comparison is local and certain, so a round trip adds nothing. Core's answer is still mapped, for a client that skips the check.

### TD-002: Sent once, every answer clears the fields, and an unknown outcome is said as such

Implements: FR-ACC-03, NFR-SEC-01, NFR-COM-05, NFR-COM-06

`CoreAccountsClient.changeOwnPassword` sends the request once, with the token and the 1 s timeout of the other account changes. `AuthContext.changePassword` ends the session on `401`, like `updateProfile` and `deleteAccount`.

The screen maps the answers as follows:

| Answer | Message |
|---|---|
| `204` | Password changed. Use the new password the next time you sign in. |
| `422 CURRENT_PASSWORD_INCORRECT` | The current password is wrong. Nothing was changed. |
| `422 PASSWORD_UNCHANGED` | The new password must be different from the current one. |
| `400 VALIDATION_ERROR` | The existing "check the submitted fields" message. |
| `503`, nginx's `502` or `504` for an unreachable core, timeout, network failure | The change could not be confirmed and may have gone through. Try again; if the current password is then refused, the new one is already in use. |
| `401` | The session ends and the screen asks the person to sign in again. |

After every answer the three fields are cleared, whether it succeeded or failed. The form stays, so the person can type again and resend.

The unknown-outcome sentence matters because the request is not idempotent. A timeout can arrive after core committed the change. Resending the same body is then answered `CURRENT_PASSWORD_INCORRECT`. The message tells the person what that means, instead of letting them think their password is broken.

Errors show the correlation id, as the other account messages do.

Alternatives:

- **Retry `503` and timeouts automatically.** Rejected. A retry after a committed change is answered `422`, which would report a wrong password for a change that worked (NFR-COM-06).
- **Keep the passwords after a failure for a one-click retry, as purchases keep their intent.** Rejected. The issue asks that no password stays on screen. A purchase intent holds no secret, and a password kept in memory or session storage would.
- **Sign the person out after a change.** Rejected. Core keeps the token valid, and signing out would add a step without protecting anything, since other tokens stay valid too.

## Cross-component interaction

- **web → core, `POST /api/v1/accounts/me/password`**, `contracts/openapi/core-v1.yaml`.
  - Synchronous: the person waits for the outcome on screen (NFR-COM-04).
  - 1 s timeout, no retry (TD-002).
  - Core down: the unknown-outcome message, also for the `502` or `504` that nginx answers when core crashed or did not answer (the shared `isUnavailable` rule), and the rest of the app keeps working.
  - Duplicates: never sent automatically. A manual repeat after a committed change gets `422 CURRENT_PASSWORD_INCORRECT`, which the message explains.
  - Consistency: core changes the password in one transaction; web holds no state.

## Data

Web stores nothing new. Passwords live only in the form's state while typed, and are cleared after each answer. They are never written to session storage or logged.

## Risks / Trade-offs

- **[A timeout after a committed change]** → The person may type the old password again and get `CURRENT_PASSWORD_INCORRECT`. The unknown-outcome message says beforehand that this means the new password is in use.
- **[Clearing the fields on a wrong current password]** → The person types the new password twice again. Accepted: the issue asks that no password stays on screen after a failure.

## Migration Plan

- No data or service migration.
- **Rollback.** Revert the commit. The form goes, and core's endpoint stays unused as before.
