# Tasks: Passenger Web App Account and Authentication Screens

## 1. HTTP Client Extensions and Core Accounts API

- [x] 1.1 Extend `BackendClient` (`web/src/api/client.ts`) with `patch<T>()`, `delete()`, `204 No Content` handling, and `token?: string` in `RequestOptions` to send `Authorization: Bearer <token>`. Add unit test `test_fr_acc_02_client_sends_bearer_token_and_handles_204` in `web/src/api/client.test.ts`. (Refs: FR-ACC-02, FR-ACC-03, FR-ACC-05, TD-002)
- [x] 1.2 Create `CoreAccountsClient` (`web/src/api/coreAccounts.ts`) implementing `registerAccount`, `createSession`, `getOwnAccount`, `updateOwnAccount`, and `deleteOwnAccount` matching `contracts/openapi/core-v1.yaml` with 1000 ms timeout on mutations. Add unit tests `test_fr_acc_01_register_and_login_api_calls` in `web/src/api/coreAccounts.test.ts`. (Refs: FR-ACC-01, FR-ACC-02, FR-ACC-03, FR-ACC-05, NFR-COM-05, TD-002)

## 2. Auth Session Context and JWT Role Decoding

- [x] 2.1 Implement `AuthProvider` and `useAuth()` (`web/src/auth/AuthContext.tsx`) storing `access_token` in `sessionStorage`, decoding JWT claims (`sub`, `role`, `exp`), handling sign-in/sign-out, and clearing expired or `401` sessions. Add unit tests `test_fr_acc_02_session_storage_and_sign_out` and `test_fr_acc_04_jwt_role_decoding` in `web/src/auth/AuthContext.test.tsx`. (Refs: FR-ACC-02, FR-ACC-04, TD-001)

## 3. Account Screens, Translations, and Staff Role Gating

- [x] 3.1 Add `en` and `pt` translation keys (`web/src/i18n/en.ts`, `web/src/i18n/pt.ts`) for sign-up, sign-in, sign-out, profile, account deletion, error codes (`INVALID_CREDENTIALS`, `EMAIL_ALREADY_REGISTERED`, `AUTHENTICATION_REQUIRED`, `VALIDATION_ERROR`), and staff access restriction; update `web/src/styles.css` for accessible mobile-first form controls. Verify `npm run lint` and `test_nfr_usa_04_language_switching` pass. (Refs: NFR-USA-01, NFR-USA-04)
- [x] 3.2 Implement `AccountPage` (`web/src/pages/AccountPage.tsx`) covering sign-up, sign-in, profile view/edit (`display_name`), sign-out, and confirmed account deletion, and wire `AuthProvider` and `/staff` role gating into `web/src/App.tsx`. Add component tests `test_fr_acc_01_signup_and_duplicate_email`, `test_fr_acc_02_signin_signout_and_invalid_credentials`, `test_fr_acc_03_profile_update`, `test_fr_acc_05_account_deletion`, and `test_fr_acc_04_staff_route_gating` in `web/src/pages/AccountPage.test.tsx` and `web/src/App.test.tsx`. (Refs: FR-ACC-01, FR-ACC-02, FR-ACC-03, FR-ACC-04, FR-ACC-05, TD-003)

## 4. Review Follow-up (PR #77)

- [x] 4.1 Restore the `add-web-app-shell` review fixes reverted by the first implementation commit: UUID v4 fallback in `generateCorrelationId()` (`web/src/api/client.ts`), `<html lang>` sync in `web/src/i18n/index.tsx`, the `GET` timeout/retry and `POST` no-retry `REQUEST_TIMEOUT` assertions in `web/src/api/client.test.ts`, and the `App`-level `test_nfr_usa_04_language_switching` in `web/src/i18n/i18n.test.tsx`. Verify with `npm test`. (Refs: NFR-COM-05, NFR-USA-04)
- [x] 4.2 Add failure tests for sign-in `503` and for `401` on `GET`/`PATCH /api/v1/accounts/me`: `test_fr_acc_02_signin_dependency_unavailable_stores_no_token` and `test_fr_acc_03_expired_token_clears_session` in `web/src/pages/AccountPage.test.tsx`. (Refs: FR-ACC-02, FR-ACC-03, NFR-COM-05)
- [x] 4.3 Expose `loadError` and `reloadAccount()` from `AuthProvider`; render the translated error with `correlation_id`, a retry button and an always-available sign-out in `AccountPage`; format `created_at` in `Europe/Lisbon`. Add `test_nfr_avl_03_profile_load_failure_shows_retry_and_sign_out` and `test_fr_acc_03_created_at_shown_in_lisbon_time`. (Refs: FR-ACC-03, NFR-AVL-03, TD-004)
- [x] 4.4 Add account deletion failure tests `test_fr_acc_05_delete_expired_token_clears_session` and `test_fr_acc_05_delete_dependency_unavailable_keeps_session`. (Refs: FR-ACC-05, NFR-COM-05, NFR-COM-06)
- [x] 4.5 Add `getOwnAccount` and `updateOwnAccount` unit test `test_fr_acc_03_get_and_update_own_account_api_calls` in `web/src/api/coreAccounts.test.ts`. (Refs: FR-ACC-03)

## 5. Verification and Review Evidence

- [x] 5.1 Run `npm run lint`, `npm test`, `npm run build` in `web/`, and `openspec validate add-web-accounts-auth --strict`; confirm all pass. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 5.2 Write `review.md` in `openspec/changes/add-web-accounts-auth/` with PASS or DEFERRED verdicts for every requirement and acceptance criterion using fresh command outputs from this session, including a DEFERRED row with a follow-up issue for FR-ACC-03 notification contact data. (Refs: NFR-TST-09)

## Workflow follow-up

- Open a pull request for Issue #57 on `feat/add-web-accounts-auth` with green CI and teammate approval.
- Archive `add-web-accounts-auth` as the final commit of the implementation PR.
