# Design

## Context

`web` currently has the application shell, History-API router (`/`, `/lines`, `/tickets`, `/subscriptions`, `/account`, `/staff`), `I18nProvider` (`en`/`pt`), and `BackendClient` (`GET` and `POST` only, 200 ms default timeout). `contracts/openapi/core-v1.yaml` defines `POST /api/v1/accounts`, `POST /api/v1/sessions`, `GET /api/v1/accounts/me`, `PATCH /api/v1/accounts/me`, and `DELETE /api/v1/accounts/me`, issuing RS256 JWTs whose claims (`sub`, `role`, `iss`, `aud`, `iat`, `exp`) are specified in `contracts/tokens/access-token-v1.schema.json`. See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Implement sign-up, sign-in, sign-out, profile view/update, and account deletion in `web` against `core-v1.yaml`.
- Store the Core JWT in `sessionStorage`, decode its `sub`, `role`, and `exp` claims solely as UI hints, and attach `Authorization: Bearer <token>` on authenticated requests.
- Gate `/staff` navigation and route rendering to `role === "staff"` (Invariant 2: backend still enforces JWT/role independently).
- Keep all UI strings in `en`/`pt` translation dictionaries and handle `error.code` values explicitly.

**Non-Goals:**
- Staff account registration UI (staff accounts cannot self-register per `core-v1.yaml` TD-010).
- Token refresh flow (there are no refresh tokens per ADR-005; tokens expire after 30 minutes).
- Notification channel preference or extra contact fields not present in `core-v1.yaml` `Account` / `AccountUpdate` (`email` and `display_name` are the Core account fields). Where FR-ACC-03 "contact data used for notifications" lives is an open team decision in the project context (core `Account` versus `notification`); it is DEFERRED in `review.md` with a follow-up issue rather than assumed here.

## Decisions

### TD-001 — `sessionStorage` for JWT Persistence and Client-Side Claim Decoding as UI Hint Only
Serves: FR-ACC-02, FR-ACC-04, Invariant 2

Store the `access_token` string in `window.sessionStorage` (key `metro_access_token`) inside `AuthProvider` (`web/src/auth/AuthContext.tsx`). Decode the base64url JWT payload in the browser only to extract `sub`, `role`, and `exp` for UI state (showing `/staff` nav and profile state). If `exp` is in the past or a backend returns `401 AUTHENTICATION_REQUIRED`, clear the stored token.

Alternatives considered:
- **`localStorage`**: Persists across browser sessions even for shared devices and increases exposure window for a 30-minute token with no refresh token.
- **In-memory React state only**: Loses session on page reload or deep-link navigation.

### TD-002 — Extend `BackendClient` with `PATCH`, `DELETE`, `204 No Content`, and Bearer `token`
Serves: FR-ACC-01, FR-ACC-02, FR-ACC-03, FR-ACC-05, NFR-COM-04, NFR-COM-05, NFR-COM-06

- **Communication**: Synchronous REST over `fetch` (`NFR-COM-04`) to `core` (`contracts/openapi/core-v1.yaml`), via `ServiceClient` / `CoreAccountsClient` (`web/src/api/coreAccounts.ts`).
- **Methods & 204 handling**: Add `patch<T>()` and `delete()` to `BackendClient` (`web/src/api/client.ts`), handle HTTP `204 No Content` without calling `response.json()`, and accept `token?: string` in `RequestOptions` to set `Authorization: Bearer <token>`.
- **Timeouts, retries, & failure**: `GET /api/v1/accounts/me` uses the default 200 ms consultation timeout with 1 retry (50 ms backoff) on network/503 errors (`NFR-PRF-01`). `POST` (register/login), `PATCH` (profile update), and `DELETE` (account deletion) are never auto-retried (`NFR-COM-06`) and use a 1000 ms per-call timeout override so password hashing/DB writes do not prematurely abort at 200 ms (`NFR-COM-05`). Failures surface typed `ApiError` (`INVALID_CREDENTIALS`, `EMAIL_ALREADY_REGISTERED`, `AUTHENTICATION_REQUIRED`, `VALIDATION_ERROR`, `DEPENDENCY_UNAVAILABLE`, `REQUEST_TIMEOUT`) with `correlation_id`.

Alternatives considered:
- **Separate `fetch` wrapper for auth**: Rejected (violates DRY and bypasses `X-Correlation-Id` and `ApiError` handling).

### TD-003 — Role-Based Staff Route Gating in `App.tsx`
Serves: FR-ACC-04, NFR-USA-01

Hide the `Staff` navigation link unless `session?.role === "staff"`. When an unauthenticated user or `passenger` navigates directly to `/staff` via URL, render an explicit localized access-restricted view (with link to `/account` sign-in for unauthenticated users) instead of staff operations.

Alternatives considered:
- **Redirect silently to `/`**: Confusing when testing deep links to `/staff`; showing an explicit access-denied message is clearer and testable.

### TD-004 — Explicit Profile Load Failure State with Manual Retry
Serves: FR-ACC-03, NFR-AVL-03, NFR-COM-05

When `GET /api/v1/accounts/me` fails with anything other than `401` (`DEPENDENCY_UNAVAILABLE`, `REQUEST_TIMEOUT` after the single consultation retry), `AuthProvider` keeps the token and exposes the `ApiError` as `loadError` plus a `reloadAccount()` action. `AccountPage` renders the translated message with `correlation_id`, a retry button, and the sign-out button, which is rendered outside the loaded-profile branch so it is always reachable while a token is held. `created_at` is formatted with `Intl.DateTimeFormat(locale, { timeZone: "Europe/Lisbon" })`.

Alternatives considered:
- **Automatic retry loop**: Rejected; the `BackendClient` already retries once, and repeated polling adds load to a struggling Core while hiding the failure from the user.
- **Sign the user out on any load failure**: Rejected; the token is still valid, and a temporary Core outage should not discard the session (NFR-AVL-03).

## Risks / Trade-offs

- [Risk: Core backend endpoints (`x-implemented: false` on `core-v1.yaml` until `FEAT-CORE-02` lands) return 404/501 against live Core] → Mitigation: `web` unit/component tests mock `fetch` using the exact `core-v1.yaml` request/response schemas and examples; live E2E tests are tracked in Issue #62.
- [Risk: Password minimum length mismatch] → Mitigation: Enforce `minLength: 12` on sign-up form validation matching `AccountRegistration` in `core-v1.yaml`.

## Migration / Rollback Plan

All changes are additive within `web/src/`. No database migrations, Dockerfiles, or backend contracts are modified. Rollback is reverting the PR commit.
