# Design: Staff Accounts Screen

## Context

Core serves `POST /api/v1/admin/accounts` and `GET /api/v1/admin/accounts?role=staff` since #166 (`add-staff-account-creation`, TD-001 to TD-005). The web staff area already has a pattern for staff screens:

- `StaffArea` gates on the token's role;
- `StaffProvider` holds the clients and the token;
- `useStaffResource` and `useStaffWrite` handle reads, writes and core's `401`/`403`;
- `rules.ts` checks input before sending.

This change adds one screen to that pattern.

## Goals / Non-Goals

**Goals:** list staff accounts, create one, handle every answer of the contract without losing the input, and never show the password again.

**Non-Goals:**

- removing staff access or resetting another account's password (no endpoint exists);
- paging (core returns every staff account in one page, TD-004 of `add-staff-account-creation`);
- the password change itself (#159, PR #178).

## Decisions

### TD-001: A staff screen like the others, at `/staff/accounts`

Serves FR-ACC-04, NFR-SEC-01.

The screen is one more section of `StaffArea`. It is added to the menu and the staff navigation, and reached through the same role gate. The browser's role is a hint: core decides on every call, a `401` ends the session, and a `403` shows the access notice (TD-001 of `add-web-network-administration`).

- *Alternative: a page outside the staff area, for example under Account.* Rejected: it would need its own gate and would split staff functionality across two places.

### TD-002: The contract's rules checked before sending, with the password typed twice

Serves FR-ACC-02, NFR-SEC-06, NFR-USA-04.

`staffAccountBody(draft)` in `rules.ts` returns the body or the first broken rule. The rules are core's (`core/accounts/api.py`):

- the email matches one `@`, no whitespace and a dot in the domain, and is at most 320 characters;
- the display name has 1 to 100 characters;
- the password has 12 to 200 characters.

Lengths count code points, as Python does. The email and display name are trimmed, as registration trims the email, and a blank display name is refused even though core would take spaces. The password is sent exactly as typed.

The password is typed twice, because an account created with a typo cannot be used and its email stays taken (staff accounts cannot be deleted). Core still validates, and its `400` shows the staff validation message.

- *Alternative: rely on the browser's `required`/`minLength`, as the registration form does.* Rejected: the staff screens show translated rule messages and keep the input (TD-004 of `add-web-network-administration`). The browser's own messages are not translated with the app.
- *Alternative: a show-password toggle instead of the second field.* Rejected: the screen is used on shared office computers, and the toggle still leaves a typo unnoticed when not used.

### TD-003: Sent once with the staff write timeout; Send again is safe because the email is unique

Serves NFR-COM-05, NFR-COM-06.

The creation is a staff write: 10 s per attempt, never retried by the client (`STAFF_WRITE_TIMEOUT_MS`). Hashing with argon2id makes it slower than a read. Core takes no `Idempotency-Key` for this endpoint (TD-003 of `add-staff-account-creation`), and none is needed: a repeated request answers `409 EMAIL_ALREADY_REGISTERED`, so no account is created twice.

A new write kind, `unique-create`, makes `useStaffWrite` offer **Send again** after an unconfirmed answer (`503`, timeout, network failure) and reload the list. Its message says that if the account is now listed it was created, and that sending again never creates a second one. The plain `create` kind gives no resend, which is right where a resend could duplicate. That isn't the case here.

A `409` on a resend needs its own message. The usual one for a taken email says to use another email, which after a lost `201` would lead staff to create a second account for the same person. So when **Send again** of a `unique-create` answers `409 EMAIL_ALREADY_REGISTERED`, the list is reloaded and the message says that the earlier attempt created the account if its email is listed, and to share its password rather than create it again. A `409` on a first attempt keeps the usual message: no earlier attempt can explain it.

- *Alternative: the plain `create` kind.* Rejected: issue #157 asks for a retry after `503` and timeouts, and the uniqueness makes it safe.
- *Alternative: send an `Idempotency-Key` anyway.* Rejected: core ignores unknown headers, so it would only look safe.

### TD-004: The password leaves the screen once sent

Serves NFR-SEC-06.

After `201`, the form is remounted empty and the confirmation names only the email. It says to share the password privately and to change it on the Account screen. On a failure, the input, including the password, is kept so staff can correct and resend. It is never written to storage, logs or the URL.

- *Alternative: show the password in the confirmation so staff can copy it.* Rejected: issue #157 says it is never shown again, and staff typed it themselves.

## Cross-component interactions

| Call | Kind | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
| --- | --- | --- | --- | --- | --- | --- |
| web → core `GET /api/v1/admin/accounts?role=staff` | synchronous, staff read | `listStaffAccounts` in `core-v1.yaml` | 200 ms, 1 retry after 50 ms | message with correlation id and Retry. The form still works | read only | single owner (core) |
| web → core `POST /api/v1/admin/accounts` | synchronous: staff need the answer to share the password | `createStaffAccount` in `core-v1.yaml` | 10 s, no retry | "may have been created", list reloaded, Send again | unique email index: a repeat answers `409` | single owner (core), one transaction there |

## Data

No new or changed data. Core owns the accounts. The web app keeps nothing.

## Risks / Trade-offs

- **A lost `201` followed by Send again answers `409`.** The reloaded list shows the account, and the unconfirmed message tells staff to check it first.
- **Conflicts with #179 and #178.** Both edit the staff menu or translation files. They are small, textual merge conflicts.

## Rollback

Web only: revert the commit, or deploy the previous web image. Core is unaffected.
