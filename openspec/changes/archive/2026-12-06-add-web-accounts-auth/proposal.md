# Proposal

## Why

Issue #57 requires passenger sign-up, sign-in, sign-out, profile management, account deletion, JWT storage/header propagation, and staff-role route gating in the web application (`web`). Core already defines the v1 account and session contracts in `contracts/openapi/core-v1.yaml` and `contracts/tokens/access-token-v1.schema.json`, so `web` can now implement these screens against the versioned contract.

Requirements: FR-ACC-01 (Must), FR-ACC-02 (Must), FR-ACC-03 (Must), FR-ACC-04 (Must), FR-ACC-05 (Could), NFR-USA-01 (Must), NFR-USA-04 (Could), NFR-AVL-03 (Should), NFR-COM-04 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-09 (Must)

## What Changes

- Add auth/session state management (`AuthProvider` / `useAuth()`) storing the Core JWT in `sessionStorage` (cleared on sign-out, account deletion, or 401 expiry), decoding JWT payload claims (`sub`, `role`, `exp`) for UI gating, and attaching `Authorization: Bearer <token>` on authenticated `BackendClient` requests.
- Extend `BackendClient` (`web/src/api/client.ts`) to support `PATCH` and `DELETE` HTTP methods alongside `GET` and `POST`, plus optional `Authorization` bearer header injection.
- Add typed Core account/session client methods in `web/src/api/coreAccounts.ts` covering `POST /api/v1/accounts`, `POST /api/v1/sessions`, `GET /api/v1/accounts/me`, `PATCH /api/v1/accounts/me`, and `DELETE /api/v1/accounts/me`.
- Implement `/account` screens in `web/src/pages/AccountPage.tsx` for passenger registration, sign-in, sign-out, profile view/edit (`display_name`, read-only `email`, `role`, `created_at`), and account deletion with confirmation, using `error.code` translations (`INVALID_CREDENTIALS`, `EMAIL_ALREADY_REGISTERED`, `AUTHENTICATION_REQUIRED`, `VALIDATION_ERROR`).
- Gate `/staff` in `web/src/App.tsx` and navigation links so staff views are only reachable when authenticated with `role === "staff"` (and hidden or denied cleanly for unauthenticated or `passenger` users).
- Add English and Portuguese translation keys (`web/src/i18n/en.ts`, `web/src/i18n/pt.ts`) and automated Vitest unit/component tests for all account and role-gating flows.

## Capabilities

### New Capabilities

- `accounts`: Web application passenger registration, authentication, session token propagation, profile management, account deletion, and staff-role UI gating.

### Modified Capabilities

*(none)*

## Impact

- **Owning component**: `web` (`web/src/api/`, `web/src/auth/`, `web/src/pages/`, `web/src/i18n/`, `web/src/App.tsx`).
- **Contracts**: Consumes `contracts/openapi/core-v1.yaml` (`/api/v1/sessions`, `/api/v1/accounts`, `/api/v1/accounts/me`) and `contracts/tokens/access-token-v1.schema.json`. No contract or backend changes.
- **Tests**: Vitest unit and component tests in `web/src/auth/` and `web/src/pages/`.
- **Deployment / Config**: No changes to `docker-compose.yml`, `web/Dockerfile`, or `web/nginx.conf`.
