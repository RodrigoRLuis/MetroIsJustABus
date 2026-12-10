# Implementation Review

Evidence from 2026-12-10 on `feat/add-web-password-change`, from `main` at `1c89fb0`, which includes core's password change (#167). The web commands ran in `web/` with Node.js 26.14.0 on Windows. CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 22 files, 235 tests passed, 9 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-ACC-03, NFR-COM-05, TD-002: the client sends `POST /api/v1/accounts/me/password` with the Bearer token and the body `{current_password, new_password}`, and a `204` resolves. A `503` is not retried. The request is not aborted at 999 ms, times out at 1000 ms with `REQUEST_TIMEOUT`, and is not sent again (`test_fr_acc_03_change_password_request_sent_once`) | `npm test` | 0 | PASS |
| FR-ACC-03: a signed-in passenger fills the three fields and saves. Core receives the token and both passwords, the screen says the password changed, the fields are emptied, and the session stays (`test_fr_acc_03_passenger_changes_password`) | `npm test` | 0 | PASS |
| FR-ACC-02: staff see the same section and change their password with their own token (`test_fr_acc_02_staff_changes_password`) | `npm test` | 0 | PASS |
| NFR-SEC-08, TD-001: 11 and 201 characters, 6 emoji (12 UTF-16 units), a confirmation that differs, and a new password equal to the current one are each refused with their own message. Nothing is sent and the fields are kept. 200 characters is sent (`test_nfr_sec_08_password_rules_checked_before_sending`) | `npm test` | 0 | PASS |
| FR-ACC-03: a visitor who is not signed in sees no password form (`test_fr_acc_03_signed_out_sees_no_password_form`) | `npm test` | 0 | PASS |
| FR-ACC-03, NFR-COM-06: `422 CURRENT_PASSWORD_INCORRECT` and `422 PASSWORD_UNCHANGED` each show their message with the correlation id, clear the fields, and keep the session (`test_fr_acc_03_wrong_or_unchanged_password_clears_fields`) | `npm test` | 0 | PASS |
| NFR-COM-05, TD-002: a `503`, a network failure and a timeout each show that the change may have gone through and how to find out. Each submit sends one request, and the fields are cleared (`test_nfr_com_05_password_change_unknown_outcome_not_resent`) | `npm test` | 0 | PASS |
| NFR-SEC-01: a `401` ends the session, shows the session-expired notice, removes the token, and leaves no password on screen (`test_nfr_sec_01_password_change_401_ends_session`) | `npm test` | 0 | PASS |
| NFR-USA-04: the section, a broken rule and core's answer are shown in Portuguese (`test_nfr_usa_04_password_change_in_portuguese`, type check of `pt.ts` against `en.ts`) | `npm test`, `npm run lint` | 0 | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 15 mutations, all killed: length counted in UTF-16 units, minimum 11, maximum 201, no mismatch rule, no unchanged rule, fields cleared after a broken rule, fields kept after an answer, `CURRENT_PASSWORD_INCORRECT`, `DEPENDENCY_UNAVAILABLE` and `REQUEST_TIMEOUT` mapped to the generic message, no correlation id, `401` keeps the session, one retry after a failure, a 2 s timeout, a wrong path | one text replacement per mutation, then `npx vitest run` on `AccountPage.test.tsx` and `coreAccounts.test.ts` | 0 | PASS |
| Spec delta is valid | `openspec validate add-web-password-change --strict` | 0 | PASS |
| The client matches the merged contract: path, Bearer token, `PasswordChange` bounds (current 1–200, new 12–200, counted in characters), `204`, `400 VALIDATION_ERROR`, `401`, `422 CURRENT_PASSWORD_INCORRECT` and `PASSWORD_UNCHANGED`, `503` | review of `contracts/openapi/core-v1.yaml` and core's `add-password-change` delta against `web/src/api/coreAccounts.ts` and `web/src/pages/AccountPage.tsx` | — | PASS |
| FR-ACC-03, NFR-COM-06 on the real stack. A new passenger was registered through the API, then signed in through the web app in Chromium at Pixel 7 size. A wrong current password showed the wrong-password message with a correlation id and emptied the fields. The real change showed "Password changed." 240 ms after Save, emptied the fields and kept the session. A second change with the old password was refused as wrong. After signing out, the old password was refused (`Invalid email or password.`) and the new one signed in. Core's `POST /sessions` returns `401` for the old password and `200` for the new one | a Playwright script against `http://localhost:8080` (local Docker stack, core and web rebuilt from this branch) | 0 | PASS |
| NFR-USA-03: the signed-in Account screen with the section has no WCAG 2.1 A or AA violation in axe | the same Playwright script, `AxeBuilder` with the `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` tags | 0 | PASS |
| NFR-USA-03: the section works by keyboard alone | — | — | DEFERRED: the fields are native labelled inputs in a form that submits on Enter, but no keyboard run was made. Follow-up: add a password change step to the keyboard journeys of the Playwright suite. |

## AI-assisted rework

- The first test run failed on every new test. The new-password hint sits inside the label, as in the sign-up form, so the field's accessible name is "New password Minimum 12 characters". The tests now match the label by its start.
- The first mutation run left `REQUEST_TIMEOUT` mapped to the generic message alive. The unknown-outcome test now has a third submit whose fetch rejects with `AbortError`, which is what the client's 1 s timer produces, and the mutation is killed.
- Two client mutations first changed another method of `coreAccounts.ts`, because the same options block appears five times. They were anchored on the password path and rerun; both are killed.
- **Real-stack run:** the running core predated #167 and answered `404` on the endpoint. After the reviewer agreed, core and web were rebuilt from this branch with `docker build` (compose's build asked for a file-read entitlement) and only those two containers were restarted; #167 has no migration. The screenshot at phone width shows the section between the profile form and Delete Account, with the success message above the emptied fields.
- The e2e locators `getByLabel("Password")` match by substring and would now see three more fields. All three run while signed out, where the section is not shown, so none was changed.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests. The human reviewer decides on:
  - keeping the session after a change, as core keeps existing tokens valid;
  - the wording that tells a person whether an unconfirmed change went through;
  - the browser's own `minLength` check, which in a real browser can show its message before the app's length message.
