# Proposal

## Why

Since #166 (`add-staff-account-creation`), core lets staff create staff accounts at `POST /api/v1/admin/accounts` and list them at `GET /api/v1/admin/accounts?role=staff`. Nothing in the web app calls either endpoint, so the only way to give a teammate staff access is `curl` with a staff token. Issue #157 asks for a **Staff accounts** screen in the staff area.

Requirements: FR-ACC-04 (Must), FR-ACC-02 (Must), NFR-SEC-01 (Must), NFR-SEC-06 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-USA-04 (Could)

## What Changes

- **Menu entry.** The staff menu and staff navigation gain **Staff accounts** (`/staff/accounts`). As with every staff screen, passengers and visitors get the access notice and the web app sends no request.
- **List.** The screen lists who has staff access: email, display name and creation date (Lisbon time), oldest first, as core returns them.
- **Create.** A form takes an email, a display name, an initial password and the same password again. It is checked before sending, against the same rules core applies, so a mistake keeps the input and shows a translated message.
- **Answers:**
  - `201`: a confirmation naming the email, the list reloads and the form is cleared. The password is never shown again. The screen says to share it privately and that the new staff member changes it on the Account screen.
  - `409 EMAIL_ALREADY_REGISTERED`: a translated message that the email already has an account, a passenger's included. The input is kept.
  - `400`: the staff validation message. The input is kept.
  - `503`, a timeout or a network failure: the creation may have happened. The list reloads, the input is kept, and **Send again** is offered. It is safe because core never registers an email twice.
  - `401` ends the session. `403` shows the access notice.
- **Texts** in `en.ts` and `pt.ts`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `accounts`: adds the staff accounts screen in the web application (FR-ACC-04).

## Impact

- **Owning component:** core owns accounts. Core already serves both endpoints: no core, contract, event or migration change.
- **Web:**
  - `web/src/api/coreAdmin.ts`: `listStaffAccounts`, `createStaffAccount`;
  - `web/src/staff/StaffAccountsPage.tsx`, new;
  - `web/src/staff/rules.ts`: `staffAccountBody`;
  - `web/src/staff/shared.tsx`: a write kind for a creation that core keeps unique;
  - `web/src/staff/StaffArea.tsx` and `web/src/router.tsx`: menu entry and route;
  - `web/src/i18n/en.ts`, `pt.ts`.
- **Contracts:** consumes `createStaffAccount` and `listStaffAccounts` in `contracts/openapi/core-v1.yaml`, unchanged.
- **Tests:** Vitest unit and component tests in `web/`. The staff axe journey (`web/e2e/journeys/accessibility.spec.ts`) also opens `/staff/accounts`. It only reads, because a staff account cannot be deleted.
- **Documentation and deployment:** none. The web image is rebuilt by the usual pipeline.
- **Related open pull requests:** #179 (web shell redesign) also edits `StaffArea.tsx` and the translation files, and #178 adds the Account screen's password change that this screen refers to. Whichever merges second resolves a small conflict in the staff menu and translation keys.
