# Implementation Review

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-ACC-01: Passenger sign-up submits to `POST /api/v1/accounts` and handles `409 EMAIL_ALREADY_REGISTERED` (`test_fr_acc_01_register_and_login_api_calls`, `test_fr_acc_01_signup_and_duplicate_email`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| FR-ACC-02: Sign-in via `POST /api/v1/sessions` stores JWT in `sessionStorage`, sends `Authorization: Bearer <token>`, handles `401 INVALID_CREDENTIALS`, and clears session on sign-out (`test_fr_acc_02_client_sends_bearer_token_and_handles_204`, `test_fr_acc_02_session_storage_and_sign_out`, `test_fr_acc_02_signin_signout_and_invalid_credentials`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| FR-ACC-03: Authenticated profile reads `GET /api/v1/accounts/me` and updates `display_name` via `PATCH /api/v1/accounts/me` (`test_fr_acc_03_profile_update`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| FR-ACC-04: Staff navigation link and `/staff` route are restricted to `role: "staff"` JWTs (`test_fr_acc_04_jwt_role_decoding`, `test_fr_acc_04_staff_route_gating`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| FR-ACC-05: Confirmed account deletion sends `DELETE /api/v1/accounts/me` (`204`) and clears local session (`test_fr_acc_05_account_deletion`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-USA-04: `en`/`pt` translation dictionaries match keys and switch in `App` (`test_nfr_usa_04_language_switching`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-TST-05: TypeScript typecheck (`tsc --noEmit`) and production bundle (`vite build`) pass | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm run lint && npm run build"` | 0 | PASS |
| NFR-TST-09: OpenSpec strict validation passes | `openspec validate add-web-accounts-auth --strict` | 0 | PASS |
| Live Core backend integration & E2E browser flow for `/api/v1/accounts` and `/api/v1/sessions` | Core `FEAT-CORE-02` endpoints are marked `x-implemented: false` on `main` (`contracts/openapi/core-v1.yaml`); verified in Vitest with contract-aligned mocks, live E2E deferred to Issue #62 | N/A | DEFERRED |
