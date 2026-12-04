# Tasks: Passenger Web App Shell and API Integration

## 1. Frontend Test Setup and Translations

- [x] 1.1 Add `vitest`, `jsdom`, `@testing-library/react`, and `@testing-library/jest-dom` to `web/package.json`, configure `vitest` in `web/vite.config.ts`, and add `"test": "vitest run"` script. Verify `npm test` runs cleanly in `web/`. (Refs: NFR-TST-01, TD-004)
- [x] 1.2 Create typed translation dictionaries (`web/src/i18n/en.ts`, `web/src/i18n/pt.ts`) and `I18nProvider` / `useI18n()` hook (`web/src/i18n/index.tsx`); add unit tests `test_nfr_usa_04_language_switching` verifying English default and Portuguese switching with no missing keys. (Refs: NFR-USA-04, TD-002)

## 2. Typed Backend API Clients and Graceful Degradation

- [x] 2.1 Implement base `BackendClient` (`web/src/api/client.ts`) with `X-Correlation-Id` generation/propagation, `AbortController` timeout, single retry for idempotent `GET` requests, and structured `ApiError` (`code`, `message`, `correlation_id`) parsing. Add unit tests `test_nfr_avl_03_api_client_correlation_and_error_envelope` and `test_nfr_avl_03_api_client_timeout_and_retry`. (Refs: NFR-AVL-03, NFR-COM-05, TD-003)
- [x] 2.2 Implement per-service typed clients (`web/src/api/services.ts`) for `core`, `ticketing`, and `notification` (`/health`, `/version`) and an independent service-health hook (`web/src/api/useServiceHealth.ts`). Add unit test `test_nfr_avl_03_partial_backend_outage_isolates_failure` verifying one backend failing does not block healthy backends. (Refs: NFR-AVL-03, TD-003)

## 3. Responsive Application Shell, Routing, and Container Config

- [x] 3.1 Implement lightweight History-API router (`web/src/router.tsx`) and responsive mobile-first shell layout (`web/src/App.tsx`, `web/src/styles.css`) separating passenger routes (`/`, `/lines`, `/tickets`, `/subscriptions`, `/account`) and staff route (`/staff`), with language switcher and per-service status banner. Add component tests `test_nfr_usa_01_responsive_shell_and_area_routing` and `test_nfr_avl_03_degraded_banner_renders_with_correlation_id`. (Refs: NFR-USA-01, NFR-USA-04, NFR-AVL-03, TD-001)
- [x] 3.2 Add `web/nginx.conf` for SPA fallback (`try_files`) and `/api/{core,ticketing,notification}/` reverse proxying, and update `web/Dockerfile` to copy it. Verify `npm run build` and `docker compose --env-file .env.example config` succeed. (Refs: NFR-DEP-01, NFR-DEP-03, TD-003)

## 4. Verification and Review Evidence

- [x] 4.1 Run `npm run lint`, `npm test`, `npm run build` in `web/`, `docker compose --env-file .env.example build web`, and `openspec validate add-web-app-shell --strict`; confirm all pass. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 4.2 Write `review.md` in `openspec/changes/add-web-app-shell/` with PASS or DEFERRED verdicts for every claim using fresh command outputs from this session. (Refs: NFR-TST-09)

## Workflow follow-up

- Open a pull request for Issue #56 on `feat/web-app-shell` with CI green and teammate review approval.
- Archive `add-web-app-shell` before or upon squash-merging to `main`.
